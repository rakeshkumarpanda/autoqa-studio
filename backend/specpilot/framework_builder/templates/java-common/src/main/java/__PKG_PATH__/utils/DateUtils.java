package __PKG__.utils;

import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.Period;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.format.ResolverStyle;
import java.time.temporal.ChronoUnit;
import java.time.temporal.TemporalAdjusters;

/**
 * Date helpers for test data and for checking dates shown in the app.
 * Patterns use the usual Java codes: dd day, MM month, uuuu year, MMM Jan, EEE Mon.
 */
public final class DateUtils {

    private DateUtils() {
    }

    public static LocalDate today() {
        return LocalDate.now();
    }

    public static String format(LocalDate date, String pattern) {
        return date.format(DateTimeFormatter.ofPattern(pattern));
    }

    public static String format(LocalDate date) {
        return format(date, "dd/MM/uuuu");
    }

    /** Reads a date and fails with a clear message when it is not valid, for example 31/02/2024. */
    public static LocalDate parse(String text, String pattern) {
        try {
            return LocalDate.parse(text.trim(), DateTimeFormatter.ofPattern(pattern).withResolverStyle(ResolverStyle.STRICT));
        } catch (DateTimeParseException e) {
            throw new IllegalArgumentException("\"" + text + "\" is not a valid date for pattern " + pattern, e);
        }
    }

    public static LocalDate parse(String text) {
        return parse(text, "dd/MM/uuuu");
    }

    public static LocalDate addDays(LocalDate date, long days) {
        return date.plusDays(days);
    }

    public static LocalDate addMonths(LocalDate date, long months) {
        return date.plusMonths(months);
    }

    public static LocalDate addYears(LocalDate date, long years) {
        return date.plusYears(years);
    }

    public static long daysBetween(LocalDate from, LocalDate to) {
        return ChronoUnit.DAYS.between(from, to);
    }

    public static LocalDate startOfMonth(LocalDate date) {
        return date.with(TemporalAdjusters.firstDayOfMonth());
    }

    public static LocalDate endOfMonth(LocalDate date) {
        return date.with(TemporalAdjusters.lastDayOfMonth());
    }

    public static boolean isWeekend(LocalDate date) {
        return date.getDayOfWeek() == DayOfWeek.SATURDAY || date.getDayOfWeek() == DayOfWeek.SUNDAY;
    }

    /** Adds working days, skipping Saturday and Sunday. */
    public static LocalDate addBusinessDays(LocalDate date, int days) {
        LocalDate current = date;
        int step = days < 0 ? -1 : 1;
        int left = Math.abs(days);
        while (left > 0) {
            current = current.plusDays(step);
            if (!isWeekend(current)) {
                left--;
            }
        }
        return current;
    }

    public static int ageOn(LocalDate birthDate, LocalDate onDate) {
        return Period.between(birthDate, onDate).getYears();
    }

    /** A date of birth for someone who is the given age today. */
    public static LocalDate birthDateForAge(int age) {
        return today().minusYears(age);
    }

    public static String timestamp() {
        return LocalDateTime.now().format(DateTimeFormatter.ofPattern("uuuuMMdd_HHmmss"));
    }
}
