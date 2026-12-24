import android.content.Context;
import android.content.SharedPreferences;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Base64;
import java.util.TreeMap;
import java.util.TreeSet;

/** Versioned snapshot for the DUMP-protected ADB channel. No Waze account data. */
final class Moto2Backup {
    static final String EXPORT = "com.waze.moto2.BACKUP";
    static final String RESTORE = "com.waze.moto2.RESTORE";
    static final String DISTANCE = "total_distance_meters_bits";
    private static final int MAX = 16000;
    private static final String UNDO = "before_restore";
    private final SharedPreferences settings, tpms, mileage, journal;
    private final TreeMap<String, Sensor> sensors = new TreeMap<>();
    private boolean auto, speed, clock, street, pressure;
    private long bits;

    private record Sensor(String name, boolean bar, boolean fahrenheit, String limits, int battery) {}

    Moto2Backup(Context context) {
        settings = context.getSharedPreferences("moto2_settings", Context.MODE_PRIVATE);
        tpms = context.getSharedPreferences("moto2_tpms", Context.MODE_PRIVATE);
        mileage = context.getSharedPreferences("moto2_mileage", Context.MODE_PRIVATE);
        journal = context.getSharedPreferences("moto2_restore_journal", Context.MODE_PRIVATE);
    }

    private static String encode(String text) {
        return Base64.getUrlEncoder().withoutPadding().encodeToString(text.getBytes(StandardCharsets.UTF_8));
    }

    private static String decode(String text) {
        String value = new String(Base64.getUrlDecoder().decode(text), StandardCharsets.UTF_8);
        if (!encode(value).equals(text)) throw new IllegalArgumentException();
        return value;
    }

    static String digest(String value) {
        try {
            return Base64.getUrlEncoder().withoutPadding().encodeToString(
                    MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.US_ASCII)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private static boolean flag(String text) {
        if (!text.equals("0") && !text.equals("1")) throw new IllegalArgumentException();
        return text.equals("1");
    }

    String snapshot(double total) {
        boolean showClock = settings.getBoolean(Moto2Settings.SHOW_CLOCK, true);
        boolean showStreet = settings.getBoolean(Moto2Settings.SHOW_STREET, true);
        boolean showPressure = settings.getBoolean(Moto2Settings.SHOW_PRESSURE, true);
        boolean defaults = showClock && showStreet && showPressure;
        var out = new StringBuilder(defaults ? "1\t" : "2\t");
        out.append(settings.getBoolean(Moto2Settings.AUTO_CONNECT, false) ? 1 : 0).append('\t')
           .append(settings.getBoolean(Moto2Settings.SHOW_SPEED_LIMIT, false) ? 1 : 0).append('\t')
           .append(Double.doubleToLongBits(total));
        if (!defaults) {
            out.append('\t').append(showClock ? 1 : 0).append('\t').append(showStreet ? 1 : 0)
               .append('\t').append(showPressure ? 1 : 0);
        }
        for (String code : new TreeSet<>(tpms.getStringSet("codes", java.util.Collections.emptySet()))) {
            out.append('\n').append(code).append('\t').append(encode(tpms.getString(code + ".name", "")))
               .append('\t').append(tpms.getBoolean(code + ".bar", false) ? 1 : 0)
               .append('\t').append(tpms.getBoolean(code + ".fahrenheit", false) ? 1 : 0)
               .append('\t').append(tpms.getString(code + ".limits", ""));
            if (tpms.contains(code + ".battery")) out.append('\t').append(tpms.getInt(code + ".battery", 0));
        }
        String result = "M2_" + encode(out.toString());
        parse(result);
        return result;
    }

    private void parse(String token) {
        if (token == null || token.length() > MAX || !token.startsWith("M2_")) throw new IllegalArgumentException();
        String[] rows = decode(token.substring(3)).split("\n", -1);
        String[] header = rows[0].split("\t", -1);
        boolean legacy = header.length == 4 && header[0].equals("1");
        if (!legacy && (header.length != 7 || !header[0].equals("2"))) throw new IllegalArgumentException();
        clock = legacy || flag(header[4]);
        street = legacy || flag(header[5]);
        pressure = legacy || flag(header[6]);
        if (!legacy && clock && street && pressure) throw new IllegalArgumentException();
        auto = flag(header[1]);
        speed = flag(header[2]);
        bits = Long.parseLong(header[3]);
        if (bits < 0 || !Long.toString(bits).equals(header[3]) || !Double.isFinite(Double.longBitsToDouble(bits)))
            throw new IllegalArgumentException();
        sensors.clear();
        for (int i = 1; i < rows.length; i++) {
            String[] fields = rows[i].split("\t", -1);
            String code = fields[0];
            if ((fields.length != 5 && fields.length != 6) || !code.equals(Moto2Pressure.sensorCode(code))
                    || (!sensors.isEmpty() && code.compareTo(sensors.lastKey()) <= 0))
                throw new IllegalArgumentException();
            String name = decode(fields[1]);
            if (name.matches("(?s).*[\\x00-\\x1f].*")) throw new IllegalArgumentException();
            if (!fields[4].isEmpty()) {
                String[] limits = fields[4].split(",", -1);
                if (limits.length != 3) throw new IllegalArgumentException();
                double last = -1;
                for (String item : limits) {
                    double value = Double.parseDouble(item);
                    if (!Double.isFinite(value) || value < 0 || value <= last) throw new IllegalArgumentException();
                    last = value;
                }
            }
            int battery = 0;
            if (fields.length == 6) {
                if (!fields[5].matches("[1-9][0-9]{0,2}")) throw new IllegalArgumentException();
                battery = Integer.parseInt(fields[5]);
            }
            sensors.put(code, new Sensor(name, flag(fields[2]), flag(fields[3]), fields[4], battery));
        }
    }

    private static void commit(SharedPreferences.Editor editor) {
        if (!editor.commit()) throw new IllegalStateException("Preference commit failed");
    }

    private void write() {
        var editor = tpms.edit();
        for (String old : tpms.getStringSet("codes", java.util.Collections.emptySet())) {
            editor.remove(old + ".battery").remove(old + ".reading");
            editor.remove(old + ".name").remove(old + ".limits").remove(old + ".bar").remove(old + ".fahrenheit");
        }
        editor.putStringSet("codes", new TreeSet<>(sensors.keySet()));
        sensors.forEach((code, sensor) -> {
            if (sensor.battery > 0) editor.putInt(code + ".battery", sensor.battery);
            if (!sensor.name.isEmpty()) editor.putString(code + ".name", sensor.name);
            if (!sensor.limits.isEmpty()) editor.putString(code + ".limits", sensor.limits);
            editor.putBoolean(code + ".bar", sensor.bar).putBoolean(code + ".fahrenheit", sensor.fahrenheit);
        });
        commit(editor);
        commit(mileage.edit().putLong(DISTANCE, bits));
        commit(settings.edit().putBoolean(Moto2Settings.AUTO_CONNECT, auto)
                .putBoolean(Moto2Settings.SHOW_SPEED_LIMIT, speed)
                .putBoolean(Moto2Settings.SHOW_CLOCK, clock)
                .putBoolean(Moto2Settings.SHOW_STREET, street)
                .putBoolean(Moto2Settings.SHOW_PRESSURE, pressure));
    }

    void recover() {
        String previous = journal.getString(UNDO, null);
        if (previous != null) {
            parse(previous);
            write();
            commit(journal.edit().remove(UNDO));
        }
    }

    double restore(String token, String expected, double total) {
        if (journal.contains(UNDO)) throw new IllegalStateException("Recovery pending");
        String previous = snapshot(total);
        if (!("H_" + digest(previous)).equals(expected)) throw new IllegalArgumentException("Stale snapshot");
        parse(token);
        commit(journal.edit().putString(UNDO, previous));
        try {
            write();
            double restored = Double.longBitsToDouble(bits);
            if (!snapshot(Double.longBitsToDouble(mileage.getLong(DISTANCE, 0))).equals(token))
                throw new IllegalStateException("Read-back mismatch");
            commit(journal.edit().remove(UNDO));
            return restored;
        } catch (RuntimeException error) {
            parse(previous);
            write();
            commit(journal.edit().remove(UNDO));
            throw error;
        }
    }
}
