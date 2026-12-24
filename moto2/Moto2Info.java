import android.content.Context;
import java.text.Normalizer;
import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.Locale;

/** Information line on the active navigation screen. */
final class Moto2Info {
    private static final DateTimeFormatter CLOCK = DateTimeFormatter.ofPattern("HH:mm", Locale.ROOT);
    private static final String[] KEYS = {
        Moto2Settings.SHOW_CLOCK, Moto2Settings.SHOW_STREET, Moto2Settings.SHOW_PRESSURE
    };
    private int page;
    private String previous;

    void reset() {
        page = 0;
        previous = null;
    }

    boolean allDisabled(Context context) {
        for (String key : KEYS) if (Moto2Settings.read(context, key)) return false;
        return true;
    }

    private boolean available(Context context) {
        return Moto2Settings.read(context, KEYS[Math.min(page, 2)])
                && (page < 2 || page - 2 < Moto2Tpms.codes(context).length);
    }

    void move(Context context, int direction) {
        int count = 2 + Moto2Tpms.codes(context).length;
        for (int i = 0; i < count; i++) {
            page = Math.floorMod(page + direction, count);
            if (available(context)) break;
        }
        previous = null;
    }

    String text(Context context, long now) {
        if (!available(context)) {
            move(context, 1);
            if (!available(context)) return "";
        }
        if (page == 0) {
            LocalTime time = LocalTime.now();
            String clock = CLOCK.format(time);
            String arrival = Moto2Waze.arrivalTime;
            if (arrival.matches("([01]?[0-9]|2[0-3]):[0-5][0-9]")) {
                return clock + " - " + (arrival.length() == 4 ? "0" : "") + arrival;
            }
            int minutes = Moto2Waze.remainingMinutes();
            return minutes < 0 || (minutes == 0 && arrival.isEmpty()) ? clock
                    : clock + " - " + CLOCK.format(time.plusMinutes(minutes));
        }
        if (page == 1) {
            String street = Moto2Waze.currentStreet;
            if (!street.equals(previous)) {
                previous = street;
                label = ascii(street).replaceFirst("(?i)^Avenida ", "Av. ")
                        .replaceFirst("(?i)^Rodovia ", "Rod. ")
                        .replaceFirst("(?i)^Estrada ", "Estr. ");
            }
            if (label.isEmpty()) return "---";
            return label;
        }
        String code = Moto2Tpms.codes(context)[page - 2];
        String name = ascii(Moto2Tpms.name(context, code));
        return Moto2Tpms.displayReading(context, code, name.isEmpty() ? code : name);
    }

    private String label;

    private static String ascii(String text) {
        return Normalizer.normalize(text, Normalizer.Form.NFD).replaceAll("\\p{M}+", "")
                .replaceAll("[^ -~]+", " ").replaceAll(" +", " ").trim();
    }
}
