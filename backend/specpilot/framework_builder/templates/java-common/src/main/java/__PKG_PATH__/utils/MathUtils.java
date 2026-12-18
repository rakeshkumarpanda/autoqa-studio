package __PKG__.utils;

import java.math.BigDecimal;
import java.math.MathContext;
import java.math.RoundingMode;
import java.util.List;

/**
 * Number and money helpers for checking totals, taxes and discounts.
 * Money uses BigDecimal and is rounded half up to 2 decimals, the way most shops show it.
 */
public final class MathUtils {

    private static final BigDecimal HUNDRED = BigDecimal.valueOf(100);

    private MathUtils() {
    }

    public static BigDecimal money(String amount) {
        return new BigDecimal(amount).setScale(2, RoundingMode.HALF_UP);
    }

    public static BigDecimal round(BigDecimal value, int decimals) {
        return value.setScale(decimals, RoundingMode.HALF_UP);
    }

    public static BigDecimal sum(List<BigDecimal> values) {
        return values.stream().reduce(BigDecimal.ZERO, BigDecimal::add);
    }

    public static BigDecimal average(List<BigDecimal> values) {
        return values.isEmpty() ? BigDecimal.ZERO : sum(values).divide(BigDecimal.valueOf(values.size()), 2, RoundingMode.HALF_UP);
    }

    public static BigDecimal percentageOf(BigDecimal part, BigDecimal whole) {
        return whole.signum() == 0 ? BigDecimal.ZERO : part.multiply(HUNDRED).divide(whole, 2, RoundingMode.HALF_UP);
    }

    public static BigDecimal applyDiscount(BigDecimal price, BigDecimal percent) {
        return round(price.multiply(BigDecimal.ONE.subtract(percent.divide(HUNDRED, MathContext.DECIMAL64))), 2);
    }

    public static BigDecimal addTax(BigDecimal amount, BigDecimal ratePercent) {
        return round(amount.multiply(BigDecimal.ONE.add(ratePercent.divide(HUNDRED, MathContext.DECIMAL64))), 2);
    }

    public static BigDecimal taxOn(BigDecimal amount, BigDecimal ratePercent) {
        return round(amount.multiply(ratePercent).divide(HUNDRED, MathContext.DECIMAL64), 2);
    }

    public static BigDecimal lineTotal(BigDecimal unitPrice, int quantity) {
        return round(unitPrice.multiply(BigDecimal.valueOf(quantity)), 2);
    }

    /** Monthly payment for a loan (EMI), with the yearly rate in percent. */
    public static BigDecimal monthlyInstalment(BigDecimal principal, BigDecimal yearlyRatePercent, int months) {
        double rate = yearlyRatePercent.doubleValue() / 12 / 100;
        if (rate == 0) {
            return principal.divide(BigDecimal.valueOf(months), 2, RoundingMode.HALF_UP);
        }
        double factor = Math.pow(1 + rate, months);
        return round(BigDecimal.valueOf(principal.doubleValue() * rate * factor / (factor - 1)), 2);
    }

    /** True when two amounts are equal within a tolerance, for example 0.01. */
    public static boolean amountsMatch(BigDecimal actual, BigDecimal expected, BigDecimal tolerance) {
        return actual.subtract(expected).abs().compareTo(tolerance) <= 0;
    }
}
