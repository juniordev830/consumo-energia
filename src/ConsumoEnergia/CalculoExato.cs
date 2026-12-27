using System.Numerics;

namespace ConsumoEnergia;

/// <summary>
/// Keeps decimal inputs and whole minutes exact until the monetary rounding.
/// Values have already passed the estimator's nonnegative, bounded domain checks.
/// </summary>
internal static class CalculoExato
{
    // A decimal encodes a 96-bit unsigned coefficient and a scale from 0 to 28.
    private static (BigInteger Coeficiente, int Escala) Partes(decimal valor)
    {
        var bits = decimal.GetBits(valor);
        var coeficiente = ((BigInteger)(uint)bits[2] << 64) |
                          ((BigInteger)(uint)bits[1] << 32) |
                          (uint)bits[0];
        return (coeficiente, (bits[3] >> 16) & 0xff);
    }

    internal static decimal Custo(decimal watts, decimal tempo, int dias, decimal tarifa, int divisor)
    {
        // Calculate in cents as an exact rational number. Neither a repeating
        // hour fraction nor an intermediate decimal product can move a half-cent.
        BigInteger numerador = 100 * dias;
        BigInteger denominador = divisor;
        foreach (var valor in new[] { watts, tempo, tarifa })
        {
            var (coeficiente, escala) = Partes(valor);
            numerador *= coeficiente;
            denominador *= BigInteger.Pow(10, escala);
        }

        var centavos = BigInteger.DivRem(numerador, denominador, out var resto);
        if (resto * 2 >= denominador)
            centavos++;
        return (decimal)centavos / 100m;
    }

    internal static int MinutosCompletos(decimal horas)
    {
        var (coeficiente, escala) = Partes(horas);
        return (int)(coeficiente * 60 / BigInteger.Pow(10, escala));
    }
}
