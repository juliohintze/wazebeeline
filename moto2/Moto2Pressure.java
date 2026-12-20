import java.util.LinkedHashMap;
import java.util.Locale;

/** Spedal advertisement decoding and per-sensor pressure state. */
final class Moto2Pressure {
    private static final double KPA_TO_PSI = 0.145;
    private static final long CONFIRMATION_NS = 1_000_000_000L;

    record Reading(String code, double kpa, int celsius, double volts, long receivedAt) {
        double temperature(boolean fahrenheit) {
            return fahrenheit ? celsius * 1.8 + 32 : celsius;
        }
    }

    enum PressureRange { VERY_LOW, SLIGHTLY_LOW, GOOD, VERY_HIGH }

    static PressureRange range(double kpa, double[] limits) {
        if (kpa < limits[0]) return PressureRange.VERY_LOW;
        if (kpa < limits[1]) return PressureRange.SLIGHTLY_LOW;
        if (kpa <= limits[2]) return PressureRange.GOOD;
        return PressureRange.VERY_HIGH;
    }

    static final class PressureAlert {
        private final double[] limits;
        private PressureRange candidate = PressureRange.GOOD;
        private PressureRange confirmed = PressureRange.GOOD;
        private long candidateSince;

        PressureAlert(double[] limits) {
            this.limits = limits.clone();
        }

        boolean matches(double[] values) {
            return java.util.Arrays.equals(limits, values);
        }

        PressureRange accept(double kpa, long receivedAt) {
            PressureRange next = range(kpa, limits);
            // High is display-only. A pending emergency still requires acknowledgment.
            if (next == PressureRange.VERY_HIGH) next = PressureRange.GOOD;
            if (next != candidate) {
                candidate = next;
                candidateSince = receivedAt;
            }
            if (next != confirmed && (next == PressureRange.GOOD
                    || receivedAt - candidateSince >= CONFIRMATION_NS)) {
                confirmed = next;
                return next;
            }
            return null;
        }
    }

    static Reading decode(byte[] data, long receivedAt) {
        if (data == null || data.length < 15) {
            return null;
        }
        String code = String.format(Locale.ROOT, "%02X%02X%02X", data[14] & 255,
                data[13] & 255, data[12] & 255);
        return new Reading(code, (data[1] & 255) * 3.144, (data[2] & 255) - 55,
                1.22 + (data[0] & 255) / 100.0, receivedAt);
    }

    static String sensorCode(String input) {
        String code = input.trim().toUpperCase(Locale.ROOT);
        return code.matches("[0-9A-F]{6}") ? code : null;
    }

    static double factor(boolean bar) {
        return bar ? 0.01 : KPA_TO_PSI;
    }

    static double parseLimit(String entered, double factor) {
        try {
            double kpa = Double.parseDouble(entered.replace(',', '.')) / factor;
            return Double.isFinite(kpa) && kpa >= 0 ? kpa : Double.NaN;
        } catch (NumberFormatException error) {
            return Double.NaN;
        }
    }

    static boolean inOrder(double[] limits, int index) {
        return index == 0 || limits[index] > limits[index - 1];
    }

    /** One pending message per sensor, retained until the user acknowledges the group. */
    static final class Emergencies {
        private final LinkedHashMap<String, String> messages = new LinkedHashMap<>();

        boolean update(String code, PressureRange range, String message) {
            if (range != PressureRange.VERY_LOW) {
                return false;
            }
            boolean first = messages.isEmpty();
            messages.put(code, message);
            return first;
        }

        boolean active() {
            return !messages.isEmpty();
        }

        String message() {
            return String.join("\n\n", messages.values());
        }

        void acknowledge() {
            messages.clear();
        }
    }

    private Moto2Pressure() {}
}
