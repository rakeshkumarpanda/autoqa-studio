package __PKG__.utils;

import java.util.List;

/** Builds realistic test data with no extra library. Every value is unique per call. */
public final class DataUtils {

    private static final List<String> FIRST_NAMES = List.of("Aarav", "Maya", "Liam", "Olivia", "Noah", "Emma", "Arjun", "Sofia", "Ethan", "Zara", "Lucas", "Isha", "Ravi", "Hana");
    private static final List<String> LAST_NAMES = List.of("Sharma", "Smith", "Garcia", "Patel", "Brown", "Khan", "Nguyen", "Silva", "Martin", "Kim", "Rossi", "Iyer");
    private static final List<String> CITIES = List.of("Bengaluru", "London", "Austin", "Sydney", "Toronto", "Berlin", "Singapore", "Pune", "Dublin", "Chennai");
    private static final List<String> STREETS = List.of("Park Street", "High Street", "Lake View Road", "Main Road", "Station Road", "Hill Avenue");
    private static final List<String> COMPANIES = List.of("Northwind", "Contoso", "Globex", "Initech", "Umbrella Labs", "Acme Corp");

    private DataUtils() {
    }

    /** A made up person. Use the record fields, for example person.email(). */
    public record Person(String firstName, String lastName, String email, String phone, String password,
                         String dateOfBirth, String company, String street, String city, String postcode) {
        public String fullName() {
            return firstName + " " + lastName;
        }
    }

    public static String firstName() {
        return RandomUtils.randomItem(FIRST_NAMES);
    }

    public static String lastName() {
        return RandomUtils.randomItem(LAST_NAMES);
    }

    /** Uses the example.com domain, which is reserved for testing and never delivers mail. */
    public static String email(String prefix) {
        return (prefix + "." + RandomUtils.uniqueSuffix() + "@example.com").toLowerCase();
    }

    /** A 10 digit mobile number that starts with 9, 8 or 7. */
    public static String mobileNumber() {
        return RandomUtils.randomItem(List.of("9", "8", "7")) + RandomUtils.randomDigits(9);
    }

    /** A password with upper case, lower case, a digit and a symbol. */
    public static String strongPassword() {
        String body = RandomUtils.randomString(8);
        return Character.toUpperCase(body.charAt(0)) + body.substring(1) + RandomUtils.randomInt(10, 99) + "!a";
    }

    public static Person person() {
        String first = firstName();
        String last = lastName();
        return new Person(first, last, email(first + "." + last), mobileNumber(), strongPassword(),
                DateUtils.format(DateUtils.birthDateForAge(RandomUtils.randomInt(21, 60))), RandomUtils.randomItem(COMPANIES),
                RandomUtils.randomInt(1, 250) + " " + RandomUtils.randomItem(STREETS), RandomUtils.randomItem(CITIES), RandomUtils.randomDigits(6));
    }

    /** Text of an exact length, for field length checks. */
    public static String textOfLength(int length) {
        return "a".repeat(length);
    }
}
