using System.Buffers;
using System.Globalization;
using System.Text;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace ConsumoEnergia;

public sealed record Aparelho(
    [property: JsonRequired] string Nome,
    [property: JsonRequired] decimal Watts,
    [property: JsonRequired] decimal HorasPorDia,
    [property: JsonRequired] int Dias);
public sealed record Cenario(
    [property: JsonRequired] decimal TarifaPorKwh,
    [property: JsonRequired] List<Aparelho> Aparelhos);
public sealed record ConsumoAparelho(string Nome, decimal Kwh, decimal Custo);
public sealed record Relatorio(decimal TarifaPorKwh, List<ConsumoAparelho> Aparelhos, decimal TotalKwh, decimal CustoTotal);

internal static class IdentidadeAparelho
{
    internal static StringComparer Comparador { get; } = StringComparer.OrdinalIgnoreCase;

    // Controles são rejeitados antes do Trim, inclusive os que parecem espaços.
    // Caracteres de junção (ZWJ/ZWNJ) e acentos continuam permitidos.
    internal static bool NomeValido(string? nome)
    {
        if (string.IsNullOrWhiteSpace(nome) || nome.Length > 100 ||
            nome.Any(c => char.IsControl(c) || c is '\u061C' or '\u200E' or '\u200F' or
                >= '\u2028' and <= '\u202E' or >= '\u2066' and <= '\u2069'))
            return false;

        // A name made only of formatting or unattached combining marks
        // would become an apparently empty identifier in reports.
        var remaining = nome.AsSpan();
        var hasGraphicContent = false;
        while (!remaining.IsEmpty)
        {
            if (Rune.DecodeFromUtf16(remaining, out var rune, out var consumed) != OperationStatus.Done)
                return false;
            hasGraphicContent |= Rune.IsLetter(rune) || Rune.IsNumber(rune) ||
                Rune.IsPunctuation(rune) || Rune.IsSymbol(rune);
            remaining = remaining[consumed..];
        }
        return hasGraphicContent;
    }

    internal static string Chave(string nome) => nome.Trim().Normalize();
}

public static class Estimador
{
    public static Relatorio Calcular(Cenario cenario) => Calcular(cenario, null);

    // Explicit whole minutes are used only for the selected simulated appliance.
    internal static Relatorio Calcular(Cenario cenario, (string Chave, int Minutos)? tempoExato)
    {
        ArgumentNullException.ThrowIfNull(cenario);
        if (cenario.TarifaPorKwh < 0 || cenario.TarifaPorKwh > 1000)
            throw new ArgumentException("Tarifa fora do intervalo de 0 a 1000 R$/kWh.");
        if (cenario.Aparelhos is null || cenario.Aparelhos.Count is < 1 or > 500)
            throw new ArgumentException("Informe entre 1 e 500 aparelhos.");

        var nomes = new HashSet<string>(IdentidadeAparelho.Comparador);
        var linhas = new List<ConsumoAparelho>();
        decimal totalKwh = 0;
        decimal custoTotal = 0;
        foreach (var aparelho in cenario.Aparelhos)
        {
            if (aparelho is null || !IdentidadeAparelho.NomeValido(aparelho.Nome) ||
                aparelho.Watts <= 0 || aparelho.Watts > 1_000_000 ||
                aparelho.HorasPorDia < 0 || aparelho.HorasPorDia > 24 ||
                aparelho.Dias < 1 || aparelho.Dias > 31)
                throw new ArgumentException("Aparelho com nome, potencia, horas ou dias invalidos.");
            var nome = aparelho.Nome.Trim();
            var chave = IdentidadeAparelho.Chave(nome);
            if (!nomes.Add(chave))
                throw new ArgumentException("Nome de aparelho repetido.");

            var minutos = tempoExato is { } exato &&
                IdentidadeAparelho.Comparador.Equals(chave, exato.Chave)
                ? (int?)exato.Minutos : null;
            var tempo = minutos.HasValue ? minutos.Value : aparelho.HorasPorDia;
            var divisor = minutos.HasValue ? 60_000 : 1000;
            var kwh = minutos.HasValue ? aparelho.Watts * tempo * aparelho.Dias / divisor :
                aparelho.Watts / 1000m * tempo * aparelho.Dias;
            var custo = CalculoExato.Custo(aparelho.Watts, tempo, aparelho.Dias, cenario.TarifaPorKwh, divisor);
            linhas.Add(new ConsumoAparelho(nome, kwh, custo));
            totalKwh += kwh;
            custoTotal += custo;
        }
        return new Relatorio(cenario.TarifaPorKwh, linhas, totalKwh, custoTotal);
    }
}

public static class Program
{
    public static int Main(string[] args)
    {
        try
        {
            if (args.Length == 1 && args[0] == "--self-test")
            {
                SelfTest();
                Console.WriteLine("Testes internos OK");
                return 0;
            }
            var options = new JsonSerializerOptions(JsonSerializerDefaults.Web)
            {
                PropertyNameCaseInsensitive = true,
                NumberHandling = JsonNumberHandling.Strict
            };
            var outputOptions = new JsonSerializerOptions(JsonSerializerDefaults.Web) { WriteIndented = true };
            if (args.Length == 2 && args[0] == "--validate")
            {
                _ = Estimador.Calcular(ReadScenario(args[1], options));
                return 0;
            }
            var reportTotalsOnly = args.Length == 2 && args[1] == "--somente-totais"
                && !args[0].StartsWith("--", StringComparison.Ordinal);
            if (args.Length == 1 || reportTotalsOnly)
            {
                var scenario = ReadScenario(args[0], options);
                var report = Estimador.Calcular(scenario);
                Console.WriteLine(JsonSerializer.Serialize(
                    reportTotalsOnly ? OnlyTotals(report) : report, outputOptions));
                return 0;
            }
            var onlyChanged = args.Length == 4 && args[3] == "--somente-alterados";
            var comparisonTotalsOnly = args.Length == 4 && args[3] == "--somente-totais";
            if ((args.Length == 3 || onlyChanged || comparisonTotalsOnly) && args[0] == "--compare")
            {
                var before = ReadComparisonReport(args[1], options, "Cenario anterior");
                var after = ReadComparisonReport(args[2], options, "Cenario novo");
                var comparison = ComparadorCenarios.CompararRelatorios(before, after);
                object comparisonOutput = comparisonTotalsOnly
                    ? OnlyTotals(comparison)
                    : onlyChanged ? OnlyChanged(comparison) : comparison;
                Console.WriteLine(JsonSerializer.Serialize(comparisonOutput, outputOptions));
                return 0;
            }
            if ((args.Length == 3 || onlyChanged || comparisonTotalsOnly) && args[0] == "--simulate-tariff")
            {
                var tariff = ReadSimulationTariff(args[2]);
                var scenario = ReadScenario(args[1], options);
                var comparison = ComparadorCenarios.Comparar(scenario, scenario with { TarifaPorKwh = tariff });
                Console.WriteLine(JsonSerializer.Serialize(
                    comparisonTotalsOnly ? OnlyTotals(comparison) : onlyChanged ? OnlyChanged(comparison) : comparison, outputOptions));
                return 0;
            }
            var budgetTotalsOnly = args.Length == 4 && args[3] == "--somente-totais";
            if ((args.Length == 3 || budgetTotalsOnly) && args[0] == "--budget")
            {
                var limit = ReadBudget(args[2]);

                var scenario = ReadScenario(args[1], options);
                var estimate = Estimador.Calcular(scenario);
                var analysis = AnaliseOrcamento.Analisar(estimate, limit);
                object output = budgetTotalsOnly ? new
                {
                    analysis.LimiteMensal, analysis.CustoEstimado, analysis.SaldoPrevisto,
                    analysis.AcimaDoLimite, analysis.PercentualUtilizado
                } : analysis;
                Console.WriteLine(JsonSerializer.Serialize(output, outputOptions));
                return 0;
            }
            if (args.Length == 4 && args[0] == "--budget-usage")
            {
                var limit = ReadBudget(args[3]);
                var scenario = ReadScenario(args[1], options);
                Console.WriteLine(JsonSerializer.Serialize(
                    LimiteUso.Calcular(scenario, args[2], limit), outputOptions));
                return 0;
            }
            if ((args.Length == 3 || onlyChanged || comparisonTotalsOnly) && args[0] == "--simulate-all-days")
            {
                var dias = ReadSimulationDays(args[2]);
                var comparison = SimuladorDias.SimularTodos(ReadScenario(args[1], options), dias);
                Console.WriteLine(JsonSerializer.Serialize(
                    comparisonTotalsOnly ? OnlyTotals(comparison) : onlyChanged ? OnlyChanged(comparison) : comparison, outputOptions));
                return 0;
            }
            if (args.Length == 4 && args[0] == "--days-series")
            {
                var inicio = ReadSimulationDays(args[2]);
                var fim = ReadSimulationDays(args[3]);
                var serie = SimuladorDias.Serie(ReadScenario(args[1], options), inicio, fim);
                Console.WriteLine(JsonSerializer.Serialize(serie, outputOptions));
                return 0;
            }
            var daysTotalsOnly = args.Length == 5 && args[4] == "--somente-totais";
            if ((args.Length == 4 || daysTotalsOnly) && args[0] == "--simulate-days")
            {
                var dias = ReadSimulationDays(args[3]);
                var simulation = SimuladorDias.Simular(ReadScenario(args[1], options), args[2], dias);
                Console.WriteLine(JsonSerializer.Serialize(
                    daysTotalsOnly ? OnlyTotals(simulation.Comparacao) : simulation, outputOptions));
                return 0;
            }
            var hoursTotalsOnly = args.Length == 5 && args[4] == "--somente-totais";
            if ((args.Length == 4 || hoursTotalsOnly) && args[0] == "--simulate")
            {
                var hours = ReadSimulationHours(args[3], out var minutos);
                var scenario = ReadScenario(args[1], options);
                var simulation = minutos is int wholeMinutes
                    ? SimuladorHoras.SimularMinutos(scenario, args[2], wholeMinutes)
                    : SimuladorHoras.Simular(scenario, args[2], hours);
                Console.WriteLine(JsonSerializer.Serialize(
                    hoursTotalsOnly ? OnlyTotals(simulation.Comparacao) : simulation, outputOptions));
                return 0;
            }
            throw new ArgumentException(
                "Uso: dotnet run --project src/ConsumoEnergia -- CENARIO.json [--somente-totais] | --validate CENARIO.json | --compare ANTES.json DEPOIS.json [--somente-alterados|--somente-totais] | --simulate-tariff CENARIO.json TARIFA_POR_KWH [--somente-alterados|--somente-totais] | --budget CENARIO.json LIMITE_REAIS [--somente-totais] | --simulate CENARIO.json APARELHO HORAS_DECIMAIS_OU_H:MM [--somente-totais] | --simulate-days CENARIO.json APARELHO DIAS [--somente-totais] | --simulate-all-days CENARIO.json DIAS [--somente-alterados|--somente-totais] | --days-series CENARIO.json INICIO FIM | --budget-usage CENARIO.json APARELHO LIMITE_REAIS");
        }
        catch (Exception error) when (error is ArgumentException or IOException or JsonException or OverflowException or UnauthorizedAccessException)
        {
            Console.Error.WriteLine("Erro: " + SafeDiagnostic(error));
            return 2;
        }
    }

    private static int ReadSimulationDays(string value)
    {
        if (value.Length == 0 || value.Any(c => c is < '0' or > '9') ||
            !int.TryParse(value, NumberStyles.None, CultureInfo.InvariantCulture, out var days) ||
            days is < 1 or > 31)
            throw new ArgumentException("Dias simulados devem estar entre 1 e 31.");
        return days;
    }

    // Single-scenario and comparison projections share exactly the same fields.
    private static object OnlyTotals(Relatorio report) => new { report.TotalKwh, report.CustoTotal };

    // All comparison-style aggregate reports share the same shape.
    private static object OnlyTotals(ComparacaoCenarios comparison) => new
    {
        Anterior = OnlyTotals(comparison.Anterior),
        Novo = OnlyTotals(comparison.Novo),
        comparison.DiferencaTotalKwh,
        comparison.DiferencaTotalCusto
    };

    private static ComparacaoCenarios OnlyChanged(ComparacaoCenarios comparison) => comparison with
    {
        PorAparelho = comparison.PorAparelho
            .Where(row => row.DiferencaKwh != 0m || row.DiferencaCusto != 0m)
            .ToArray()
    };

    // Framework exceptions may include filesystem paths or user-supplied JSON keys.
    private static string SafeDiagnostic(Exception error) => error switch
    {
        IOException or UnauthorizedAccessException => "Falha de acesso ao arquivo JSON.",
        System.Text.DecoderFallbackException => "Arquivo JSON deve usar UTF-8 valido.",
        JsonException when error.Message == "Nome de campo JSON com Unicode incompleto." => error.Message,
        JsonException => "JSON invalido ou campos obrigatorios ausentes (tarifaPorKwh, aparelhos, nome, watts, horasPorDia, dias).",
        OverflowException => "Valor numerico fora do intervalo permitido.",
        _ => error.Message
    };

    private static Relatorio ReadComparisonReport(string path, JsonSerializerOptions options, string label)
    {
        try
        {
            return Estimador.Calcular(ReadScenario(path, options));
        }
        catch (Exception error) when (error is ArgumentException or IOException or JsonException or OverflowException or UnauthorizedAccessException)
        {
            throw new ArgumentException(label + ": " + SafeDiagnostic(error), error);
        }
    }

    private const int MaxScenarioBytes = 1_000_000;

    private static Cenario ReadScenario(string path, JsonSerializerOptions options)
    {
        var fullPath = ValidateScenarioPath(path);
        using var file = File.OpenRead(fullPath);
        if (file.Length > MaxScenarioBytes)
            throw new ArgumentException("Cenario excede limite de 1 MB.");

        var buffer = new byte[MaxScenarioBytes + 1];
        var read = file.ReadAtLeast(buffer, buffer.Length, false);
        if (read > MaxScenarioBytes)
            throw new ArgumentException("Cenario excede limite de 1 MB.");

        // Accept a UTF-8 BOM and reject malformed bytes before interpreting names.
        ReadOnlySpan<byte> content = buffer.AsSpan(0, read);
        if (content.StartsWith("\uFEFF"u8))
            content = content[3..];
        var text = new System.Text.UTF8Encoding(false, true).GetString(content);
        using var document = JsonDocument.Parse(text);
        ValidateFields(document.RootElement);
        ValidateScenarioNumericBounds(document.RootElement);
        return document.RootElement.Deserialize<Cenario>(options)
            ?? throw new ArgumentException("Esperado objeto JSON de cenario.");
    }

    // Inspect each component before accessing its descendants. These checks reject
    // stable links, including broken ones, but do not sandbox a hostile directory.
    private static string ValidateScenarioPath(string path)
    {
        string fullPath;
        try
        {
            fullPath = Path.GetFullPath(path);
        }
        catch (ArgumentException)
        {
            throw new ArgumentException("Caminho deve apontar para um arquivo JSON existente.");
        }

        // GetFullPath removes ".." lexically, which can hide a missing,
        // non-directory or linked prefix. Inspect those original components
        // before relying on the canonical path.
        var root = Path.GetPathRoot(path) ?? "";
        var parts = path[root.Length..].Split(
            [Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar],
            StringSplitOptions.RemoveEmptyEntries);
        if (parts.Contains(".."))
        {
            var prefix = Path.GetFullPath(root.Length == 0 ? "." : root);
            foreach (var part in parts.SkipLast(1))
            {
                prefix = Path.GetFullPath(Path.Combine(prefix, part));
                var prefixAttributes = File.GetAttributes(prefix);
                RejectLink(prefixAttributes);
                if ((prefixAttributes & FileAttributes.Directory) == 0)
                    throw new ArgumentException("Componente intermediario deve ser um diretorio existente.");
            }
        }

        var ancestors = new Stack<DirectoryInfo>();
        for (var directory = new FileInfo(fullPath).Directory; directory is not null; directory = directory.Parent)
            ancestors.Push(directory);

        foreach (var directory in ancestors)
            RejectLink(File.GetAttributes(directory.FullName));

        var attributes = File.GetAttributes(fullPath);
        RejectLink(attributes);
        if ((attributes & FileAttributes.Directory) != 0)
            throw new ArgumentException("Caminho deve apontar para um arquivo JSON existente.");

        if (OperatingSystem.IsLinux())
            RequireLinuxRegularFile(fullPath);

        return fullPath;
    }

    // Linux statx uses a fixed 256-byte UAPI structure; these two fields have
    // stable offsets across supported architectures. Unlike FileAttributes,
    // the type bits distinguish FIFO, sockets and devices before opening.
    [StructLayout(LayoutKind.Explicit, Size = 256)]
    private struct LinuxFileStatus
    {
        [FieldOffset(0)] public uint Mask;
        [FieldOffset(28)] public ushort Mode;
    }

    [DllImport("libc", EntryPoint = "statx")]
    private static extern int LinuxStatx(int dirfd, [MarshalAs(UnmanagedType.LPUTF8Str)] string path,
        int flags, uint mask, out LinuxFileStatus status);

    private static void RequireLinuxRegularFile(string path)
    {
        const int atCurrentDirectory = -100;
        const int noFollow = 0x100;
        const uint statxType = 0x0001;
        const int typeMask = 0xf000;
        const int regularFile = 0x8000;

        try
        {
            if (LinuxStatx(atCurrentDirectory, path, noFollow, statxType, out var status) != 0 ||
                (status.Mask & statxType) == 0 || (status.Mode & typeMask) != regularFile)
                throw new ArgumentException("Caminho deve apontar para um arquivo JSON regular.");
        }
        catch (Exception error) when (error is EntryPointNotFoundException or DllNotFoundException)
        {
            // Don't silently open an unchecked FIFO on older Linux environments.
            throw new ArgumentException("Nao foi possivel confirmar o tipo do arquivo JSON regular.");
        }
    }

    private static void RejectLink(FileAttributes attributes)
    {
        if ((attributes & FileAttributes.ReparsePoint) != 0)
            throw new ArgumentException("Caminho do cenario nao pode conter links simbolicos ou pontos de nova analise.");
    }

    // JSON numbers may be rounded by decimal conversion before domain validation.
    // Check the literal magnitude first, including exponent notation.
    private static void ValidateScenarioNumericBounds(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object)
            return;
        foreach (var property in root.EnumerateObject())
        {
            if (property.Name.Equals("tarifaPorKwh", StringComparison.OrdinalIgnoreCase))
                ValidateNumericBound(property.Value, "1000", "Tarifa");
            if (!property.Name.Equals("aparelhos", StringComparison.OrdinalIgnoreCase) ||
                property.Value.ValueKind != JsonValueKind.Array)
                continue;
            foreach (var item in property.Value.EnumerateArray())
            {
                if (item.ValueKind != JsonValueKind.Object)
                    continue;
                foreach (var field in item.EnumerateObject())
                {
                    if (field.Name.Equals("watts", StringComparison.OrdinalIgnoreCase))
                        ValidateNumericBound(field.Value, "1000000", "Potencia");
                    if (field.Name.Equals("horasPorDia", StringComparison.OrdinalIgnoreCase))
                        ValidateNumericBound(field.Value, "24", "Horas diarias");
                }
            }
        }
    }

    private static void ValidateNumericBound(JsonElement value, string maximum, string label)
    {
        if (value.ValueKind != JsonValueKind.Number)
            return; // Strict deserialization handles other JSON types.
        var literal = value.GetRawText();
        var negative = literal[0] == '-';
        var exponentIndex = literal.IndexOfAny(['e', 'E']);
        var mantissa = literal[(negative ? 1 : 0)..(exponentIndex < 0 ? literal.Length : exponentIndex)];
        var point = mantissa.IndexOf('.');
        var integerDigits = point < 0 ? mantissa.Length : point;
        var digits = mantissa.Replace(".", "", StringComparison.Ordinal);
        var significant = digits.TrimStart('0');
        if (significant.Length == 0)
            return; // Both 0 and -0 denote zero.

        long exponent = 0;
        if (exponentIndex >= 0)
        {
            var exponentText = literal.AsSpan(exponentIndex + 1);
            // A magnitude above the input size cannot be offset by the mantissa.
            if (!long.TryParse(exponentText, NumberStyles.AllowLeadingSign,
                    CultureInfo.InvariantCulture, out exponent))
                exponent = exponentText[0] == '-' ? -2L * MaxScenarioBytes : 2L * MaxScenarioBytes;
            exponent = Math.Clamp(exponent, -2L * MaxScenarioBytes, 2L * MaxScenarioBytes);
        }
        var magnitude = integerDigits - (digits.Length - significant.Length) + exponent;
        var above = magnitude > maximum.Length;
        if (magnitude == maximum.Length)
        {
            // Compare significant digits with the bound, padding either side with zeros.
            for (int i = 0; i < Math.Max(significant.Length, maximum.Length); i++)
            {
                var left = i < significant.Length ? significant[i] : '0';
                var right = i < maximum.Length ? maximum[i] : '0';
                if (left == right)
                    continue;
                above = left > right;
                break;
            }
        }
        if (negative || above)
            throw new ArgumentException(label + " fora do intervalo permitido.");
    }

    private static void ValidateFields(JsonElement value)
    {
        if (value.ValueKind == JsonValueKind.Object)
        {
            var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var property in value.EnumerateObject())
            {
                string name;
                try
                {
                    name = property.Name;
                }
                catch (InvalidOperationException error)
                {
                    // JsonDocument defers decoding escaped property names until accessed.
                    throw new JsonException("Nome de campo JSON com Unicode incompleto.", error);
                }
                if (!names.Add(name))
                    throw new ArgumentException("Campo JSON repetido.");
                ValidateFields(property.Value);
            }
        }
        else if (value.ValueKind == JsonValueKind.Array)
        {
            foreach (var item in value.EnumerateArray())
                ValidateFields(item);
        }
    }

    private static void Assert(bool condition)
    {
        if (!condition) throw new InvalidOperationException("Falha em teste interno.");
    }

    private static decimal ReadSimulationTariff(string input)
    {
        if (!decimal.TryParse(input, NumberStyles.AllowDecimalPoint,
                CultureInfo.InvariantCulture, out var tariff))
            throw new ArgumentException("Use uma tarifa numerica em R$/kWh, com ponto decimal.");

        // An input above 1000 can round to 1000 when parsed as decimal.
        var point = input.IndexOf('.');
        if (tariff > 1000m || (tariff == 1000m && point >= 0 &&
            input.AsSpan(0, point).TrimStart('0').SequenceEqual("1000") &&
            input.AsSpan(point + 1).IndexOfAnyExcept('0') >= 0))
            throw new ArgumentException("Tarifa fora do intervalo de 0 a 1000 R$/kWh.");
        return tariff;
    }

    private static decimal ReadSimulationHours(string input) => ReadSimulationHours(input, out _);

    private static decimal ReadSimulationHours(string input, out int? minutosExatos)
    {
        minutosExatos = null;
        var separator = input.IndexOf(':');
        if (separator >= 0)
        {
            if (separator is < 1 or > 2 || input.Length - separator != 3 ||
                !int.TryParse(input.AsSpan(0, separator), NumberStyles.None,
                    CultureInfo.InvariantCulture, out var wholeHours) ||
                !int.TryParse(input.AsSpan(separator + 1), NumberStyles.None,
                    CultureInfo.InvariantCulture, out var minutes) ||
                minutes >= 60 || wholeHours > 24 || (wholeHours == 24 && minutes != 0))
                throw new ArgumentException("Use H:MM entre 0:00 e 24:00, com minutos de 00 a 59.");
            minutosExatos = wholeHours * 60 + minutes;
            return minutosExatos.Value / 60m;
        }

        if (!decimal.TryParse(input, NumberStyles.AllowDecimalPoint,
                CultureInfo.InvariantCulture, out var hours))
            throw new ArgumentException("Use horas com ponto decimal ou H:MM entre 0:00 e 24:00.");

        // A fractional tail beyond decimal's precision can round 24-plus down to 24.
        var point = input.IndexOf('.');
        if (hours > 24m || (hours == 24m && point >= 0 &&
            input.AsSpan(0, point).TrimStart('0').SequenceEqual("24") &&
            input.AsSpan(point + 1).IndexOfAnyExcept('0') >= 0))
            throw new ArgumentException("Horas diarias devem estar entre zero e 24.");
        return hours;
    }

    private static decimal ReadBudget(string input)
    {
        if (!decimal.TryParse(input, NumberStyles.AllowDecimalPoint,
                CultureInfo.InvariantCulture, out var value))
            throw new ArgumentException("Use um orcamento numerico em reais, com ponto decimal.");
        // TryParse can round a long fractional tail before domain validation.
        var point = input.IndexOf('.');
        if (point >= 0 && input.Length - point > 3 &&
            input.AsSpan(point + 3).IndexOfAnyExcept('0') >= 0)
            throw new ArgumentException("Orçamento deve ser informado em centavos inteiros.");
        return value;
    }

    private static void SelfTest()
    {
        var report = Estimador.Calcular(new Cenario(0.80m, new List<Aparelho> {
            new("Lampada", 100m, 5m, 30)
        }));
        Assert(report.TotalKwh == 15m && report.CustoTotal == 12m);
        var multiple = Estimador.Calcular(new Cenario(1m, new List<Aparelho> {
            new("A", 1000m, 1m, 30),
            new("B", 500m, 2m, 30)
        }));
        Assert(multiple.TotalKwh == 60m && multiple.CustoTotal == 60m);
        var budget = AnaliseOrcamento.Analisar(report, 10m);
        Assert(budget.AcimaDoLimite && budget.SaldoPrevisto == -2m &&
            budget.PercentualUtilizado == 120m &&
            budget.MaioresCustos.Count == 1 && budget.MaioresCustos[0].Nome == "Lampada");
        var budgetInside = AnaliseOrcamento.Analisar(report, 20m);
        Assert(!budgetInside.AcimaDoLimite && budgetInside.SaldoPrevisto == 8m &&
            budgetInside.PercentualUtilizado == 60m);
        var topCosts = AnaliseOrcamento.Analisar(multiple, 100m);
        Assert(topCosts.MaioresCustos.Count == 2 &&
            topCosts.MaioresCustos[0].Nome == "A" &&
            topCosts.MaioresCustos[1].Nome == "B");
        var budgetUsageScenario = new Cenario(1m, [
            new("A", 1000m, 2m, 30),
            new("B", 1000m, 1m, 30),
        ]);
        var maxUsage = LimiteUso.Calcular(budgetUsageScenario, " a ", 50m);
        Assert(maxUsage is { Viavel: true, MinutosDiariosMaximos: 40, CustoComAjuste: 50m,
            CustoSemAparelho: 30m, CustoAtual: 90m, Aparelho: "A" });
        var impossible = LimiteUso.Calcular(budgetUsageScenario, "A", 29.99m);
        Assert(impossible is { Viavel: false, MinutosDiariosMaximos: null, CustoComAjuste: null });
        Assert(LimiteUso.Calcular(budgetUsageScenario, "A", 30m) is
            { Viavel: true, MinutosDiariosMaximos: 0, CustoComAjuste: 30m });
        Assert(LimiteUso.Calcular(budgetUsageScenario, "A", 100m).MinutosDiariosMaximos == 120);
        var centsScenario = new Cenario(1m, [new("A", 100m, 1.01m, 6)]);
        Assert(LimiteUso.Calcular(centsScenario, "A", .01m) is
            { Viavel: true, MinutosDiariosMaximos: 1, CustoComAjuste: .01m });
        Assert(LimiteUso.Calcular(centsScenario, "A", 10m).MinutosDiariosMaximos == 60);
        Assert(budgetUsageScenario.Aparelhos[0].HorasPorDia == 2m);
        Assert(Throws(() => LimiteUso.Calcular(budgetUsageScenario, "Inexistente", 50m)));
        Assert(Throws(() => LimiteUso.Calcular(budgetUsageScenario, "A", 0m)));
        var usageScenario = new Cenario(0.8m, new List<Aparelho> {
            new("Lampada", 100m, 5m, 30),
            new("Ventilador", 200m, 8m, 30)
        });
        Assert(ReadSimulationHours("2:30") == ReadSimulationHours("2.5"));
        Assert(ReadSimulationHours("00:00") == 0m && ReadSimulationHours("24:00") == 24m);
        Assert(ReadSimulationHours("01:15") == 1.25m);
        Assert(ReadSimulationHours("24.000000000000000000000000000000") == 24m);
        Assert(ReadSimulationHours("23.999999999999999999999999999999") == 24m);
        Assert(Throws(() => ReadSimulationHours("00024.000000000000000000000000000001")));
        Assert(Throws(() => ReadSimulationHours("24.000000000000000000000000000001")));
        Assert(Throws(() => ReadSimulationHours("24.1")));
        foreach (var invalid in new[] { "2:5", "2:60", "24:01", "-1:30", "2:30:00", "2:3a" })
            Assert(Throws(() => ReadSimulationHours(invalid)));
        var usageSimulation = SimuladorHoras.Simular(usageScenario, " lampada ", 2m);
        Assert(usageSimulation.Aparelho == "Lampada" &&
            usageSimulation.HorasOriginais == 5m &&
            usageSimulation.HorasSimuladas == 2m &&
            usageSimulation.Comparacao.DiferencaTotalKwh == -9m &&
            usageSimulation.Comparacao.DiferencaTotalCusto == -7.2m);
        Assert(usageScenario.Aparelhos[0].HorasPorDia == 5m &&
            usageScenario.Aparelhos[1].HorasPorDia == 8m);
        var noChange = SimuladorHoras.Simular(usageScenario, "Lampada", 5m);
        Assert(noChange.Comparacao.DiferencaTotalCusto == 0m);
        Assert(Throws(() => SimuladorHoras.Simular(usageScenario, "Inexistente", 5m)));
        Assert(Throws(() => SimuladorHoras.Simular(usageScenario, "Lampada", -1m)));
        Assert(Throws(() => SimuladorHoras.Simular(usageScenario, "Lampada", 25m)));

        Assert(Throws(() => AnaliseOrcamento.Analisar(report, 0m)));
        Assert(Throws(() => AnaliseOrcamento.Analisar(report, -1m)));
        Assert(Throws(() => AnaliseOrcamento.Analisar(report, 0.001m)));
        Assert(Throws(() => AnaliseOrcamento.Analisar(report, 50.001m)));
        Assert(Throws(() => LimiteUso.Calcular(budgetUsageScenario, "A", 50.001m)));
        Assert(AnaliseOrcamento.Analisar(report, 50.000m).SaldoPrevisto == 38m);
        Assert(ReadBudget("50.000") == 50m);
        Assert(Throws(() => ReadBudget("50.000000000000000000000000000001")));
        Assert(Throws(() => ReadBudget("50.001")));
        Assert(Throws(() => AnaliseOrcamento.Analisar(report, 1_000_001m)));
        Assert(Throws(() => Estimador.Calcular(new Cenario(1m, new List<Aparelho> {
            new("A", 100m, 25m, 30)
        }))));
        Assert(Throws(() => Estimador.Calcular(new Cenario(1m, new List<Aparelho> {
            new("A", 100m, 1m, 30),
            new("a", 100m, 1m, 30)
        }))));
        var nomeComposto = new Cenario(1m, [new("Lâmpada", 100m, 2m, 30)]);
        var nomeDecomposto = new Cenario(1m, [new("La\u0302mpada", 100m, 1m, 30)]);
        var mesmaLampada = ComparadorCenarios.Comparar(nomeComposto, nomeDecomposto);
        Assert(mesmaLampada.PorAparelho.Count == 1 &&
            mesmaLampada.PorAparelho[0] is { Nome: "La\u0302mpada", DiferencaKwh: -3m });
        Assert(Throws(() => Estimador.Calcular(new Cenario(1m,
            [nomeComposto.Aparelhos[0], nomeDecomposto.Aparelhos[0]]))));
        Assert(Estimador.Calcular(new Cenario(1m,
            [nomeComposto.Aparelhos[0], new("Lampada", 100m, 1m, 30)])).Aparelhos.Count == 2);
        Assert(SimuladorHoras.Simular(nomeComposto, " LA\u0302MPADA ", 1m).Aparelho == "Lâmpada");
        Assert(LimiteUso.Calcular(nomeComposto, "La\u0302mpada", 3m).MinutosDiariosMaximos == 60);

        var before = new Cenario(1m, new List<Aparelho> {
            new("A", 1000m, 1m, 30)
        });
        var after = new Cenario(0.8m, new List<Aparelho> {
            new("A", 500m, 1m, 30),
            new("B", 100m, 2m, 30)
        });
        var comparison = ComparadorCenarios.Comparar(before, after);
        Assert(comparison.DiferencaTotalKwh == -9m && comparison.DiferencaTotalCusto == -13.2m);
        Assert(comparison.PorAparelho.Count == 2 &&
            comparison.PorAparelho[0].Nome == "A" &&
            comparison.PorAparelho[0].DiferencaCusto == -18m &&
            comparison.PorAparelho[1].Nome == "B" &&
            comparison.PorAparelho[1].CustoAnterior == 0m);
        Assert(Throws(() => ComparadorCenarios.Comparar(before,
            new Cenario(-1m, new List<Aparelho> { new("A", 10m, 1m, 1) }))));

        // The CLI must reject oversized input before JSON deserialization.
        var oversizedPath = Path.Combine(Path.GetTempPath(), "energia-" + Guid.NewGuid() + ".json");
        try
        {
            File.WriteAllText(oversizedPath, new string(' ', 1_000_001));
            var readOptions = new JsonSerializerOptions(JsonSerializerDefaults.Web);
            Assert(Throws(() => ReadScenario(oversizedPath, readOptions)));
        }
        finally
        {
            if (File.Exists(oversizedPath))
                File.Delete(oversizedPath);
        }

        TestRequiredScenarioFields();

        // A damaged UTF-8 byte inside an otherwise valid JSON string must be
        // rejected, not silently converted to a replacement character.
        var encodingPath = Path.Combine(Path.GetTempPath(), "energia-utf8-" + Guid.NewGuid() + ".json");
        try
        {
            var readOptions = new JsonSerializerOptions(JsonSerializerDefaults.Web);
            var validText = """{"tarifaPorKwh":1,"aparelhos":[{"nome":"Lâmpada","watts":100,"horasPorDia":1,"dias":1}]}""";
            File.WriteAllText(encodingPath, validText, new System.Text.UTF8Encoding(false, true));
            Assert(ReadScenario(encodingPath, readOptions).Aparelhos[0].Nome == "Lâmpada");

            var utf8WithBom = System.Text.Encoding.UTF8.GetPreamble()
                .Concat(System.Text.Encoding.UTF8.GetBytes(validText)).ToArray();
            File.WriteAllBytes(encodingPath, utf8WithBom);
            Assert(ReadScenario(encodingPath, readOptions).Aparelhos[0].Nome == "Lâmpada");

            var utf16 = System.Text.Encoding.Unicode.GetPreamble()
                .Concat(System.Text.Encoding.Unicode.GetBytes(validText)).ToArray();
            File.WriteAllBytes(encodingPath, utf16);
            Assert(Throws(() => ReadScenario(encodingPath, readOptions)));

            var malformed = System.Text.Encoding.UTF8.GetBytes(
                """{"tarifaPorKwh":1,"aparelhos":[{"nome":"X","watts":100,"horasPorDia":1,"dias":1}]}""");
            var invalidByteIndex = Array.IndexOf(malformed, (byte)'X');
            Assert(invalidByteIndex >= 0);
            malformed[invalidByteIndex] = 0xFF;
            File.WriteAllBytes(encodingPath, malformed);
            Assert(Throws(() => ReadScenario(encodingPath, readOptions)));
            File.WriteAllText(encodingPath,
                """{"tarifaPorKwh":1,"aparelhos":[{"nome":"X","watts":20,"WATTS":60,"horasPorDia":1,"dias":1}]}""");
            Assert(Throws(() => ReadScenario(encodingPath, readOptions)));
        }
        finally
        {
            if (File.Exists(encodingPath))
                File.Delete(encodingPath);
        }

    }

    private static void TestRequiredScenarioFields()
    {
        var path = Path.Combine(Path.GetTempPath(), "energia-campos-" + Guid.NewGuid() + ".json");
        try
        {
            var options = new JsonSerializerOptions(JsonSerializerDefaults.Web)
            {
                NumberHandling = JsonNumberHandling.Strict
            };
            const string valid = """{"tarifaPorKwh":0,"aparelhos":[{"nome":"Lampada","watts":100,"horasPorDia":0,"dias":1}]}""";
            File.WriteAllText(path, valid);
            var scenario = ReadScenario(path, options);
            Assert(scenario.TarifaPorKwh == 0m && scenario.Aparelhos[0].HorasPorDia == 0m);

            foreach (var field in new[] {
                "\"tarifaPorKwh\":0,", "\"nome\":\"Lampada\",",
                "\"watts\":100,", "\"horasPorDia\":0,", ",\"dias\":1"
            })
            {
                File.WriteAllText(path, valid.Replace(field, "", StringComparison.Ordinal));
                Assert(ThrowsJson(() => ReadScenario(path, options)));
            }
            File.WriteAllText(path, """{"tarifaPorKwh":0}""");
            Assert(ThrowsJson(() => ReadScenario(path, options)));
        }
        finally
        {
            File.Delete(path);
        }
    }

    private static bool ThrowsJson(Action action)
    {
        try { action(); return false; }
        catch (JsonException) { return true; }
    }

    private static bool Throws(Action action)
    {
        try { action(); return false; }
        catch (ArgumentException) { return true; }
    }
}
