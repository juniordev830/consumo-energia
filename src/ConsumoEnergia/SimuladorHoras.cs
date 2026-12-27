namespace ConsumoEnergia;

public sealed record SimulacaoHoras(
    string Aparelho,
    decimal HorasOriginais,
    decimal HorasSimuladas,
    ComparacaoCenarios Comparacao);

/// <summary>
/// Simulates one appliance's daily usage change without modifying source input.
/// Difference = new scenario minus original; negative values indicate reduction.
/// </summary>
public static class SimuladorHoras
{
    public static SimulacaoHoras Simular(Cenario cenario, string nomeAparelho, decimal horasPorDia)
        => Simular(cenario, nomeAparelho, horasPorDia, null);

    internal static SimulacaoHoras SimularMinutos(Cenario cenario, string nomeAparelho, int minutos)
    {
        if (minutos is < 0 or > 1440)
            throw new ArgumentException("Minutos diarios devem estar entre zero e 1440.");
        // A fraction of an hour terminates in decimal exactly when minutes
        // are divisible by 3. Preserve the identical decimal-hour output in
        // that case; otherwise use the explicit minute count for calculation.
        return Simular(cenario, nomeAparelho, minutos / 60m, minutos % 3 == 0 ? null : minutos);
    }

    private static SimulacaoHoras Simular(Cenario cenario, string nomeAparelho, decimal horasPorDia, int? minutosExatos)
    {
        ArgumentNullException.ThrowIfNull(cenario);
        // Run the same range and duplicate-name validation as the existing estimator.
        var anterior = Estimador.Calcular(cenario);
        if (!IdentidadeAparelho.NomeValido(nomeAparelho))
            throw new ArgumentException("Nome do aparelho invalido.", nameof(nomeAparelho));
        if (horasPorDia < 0m || horasPorDia > 24m)
            throw new ArgumentOutOfRangeException(nameof(horasPorDia),
                "Horas diarias devem estar entre zero e 24.");

        var nome = IdentidadeAparelho.Chave(nomeAparelho);
        var appliance = cenario.Aparelhos.SingleOrDefault(a =>
            IdentidadeAparelho.Comparador.Equals(IdentidadeAparelho.Chave(a.Nome), nome));
        if (appliance is null)
            throw new ArgumentException("Aparelho nao encontrado no cenario.", nameof(nomeAparelho));

        var updated = new Cenario(cenario.TarifaPorKwh, cenario.Aparelhos.Select(a =>
            IdentidadeAparelho.Comparador.Equals(IdentidadeAparelho.Chave(a.Nome), nome)
                ? a with { HorasPorDia = horasPorDia }
                : a).ToList());
        return new SimulacaoHoras(
            appliance.Nome.Trim(), appliance.HorasPorDia, horasPorDia,
            ComparadorCenarios.CompararRelatorios(anterior,
                Estimador.Calcular(updated, minutosExatos is int minutos ? (nome, minutos) : null)));
    }
}
