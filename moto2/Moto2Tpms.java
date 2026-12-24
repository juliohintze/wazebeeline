import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.bluetooth.BluetoothManager;
import android.bluetooth.le.BluetoothLeScanner;
import android.bluetooth.le.ScanCallback;
import android.bluetooth.le.ScanFilter;
import android.bluetooth.le.ScanResult;
import android.bluetooth.le.ScanSettings;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.SystemClock;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import java.text.DateFormat;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.TreeSet;

/** Settings UI and monitoring for Spedal broadcast sensors. */
public final class Moto2Tpms {
    private static final int MANUFACTURER = 0x00ac;
    private static final TreeSet<String> warned = new TreeSet<>();
    private static final HashMap<String, Moto2Pressure.PressureAlert> PRESSURE_ALERTS = new HashMap<>();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static BluetoothLeScanner beelineScanner;
    private static ScanCallback beelineCallback;
    private static final Runnable RETRY_BEELINE_SCAN = Moto2Waze::refreshTpmsMonitoring;

    public interface Rows {
        View create(Context context, String title);
        void subtitle(View row, String subtitle);
    }

    private static List<ScanFilter> sensorFilter() {
        return List.of(new ScanFilter.Builder().setManufacturerData(MANUFACTURER, new byte[0]).build());
    }

    private static Moto2Pressure.Reading sensorReading(ScanResult result) {
        if (result.getScanRecord() == null) {
            return null;
        }
        byte[] data = result.getScanRecord().getManufacturerSpecificData(MANUFACTURER);
        long age = SystemClock.elapsedRealtimeNanos() - result.getTimestampNanos();
        return Moto2Pressure.decode(data, System.currentTimeMillis() - age / 1_000_000);
    }

    static void updateAlertScan(Context context, boolean monitoring) {
        MAIN.removeCallbacks(RETRY_BEELINE_SCAN);
        if (!monitoring || context == null
                || context.checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN)
                        != PackageManager.PERMISSION_GRANTED) {
            stopBeelineScan();
            return;
        }
        SharedPreferences settings = prefs(context);
        var monitored = new HashMap<String, double[]>();
        boolean batteryMonitoring = false;
        for (String code : codes(context)) {
            batteryMonitoring |= settings.contains(code + ".battery");
            double[] limits = thresholds(settings, code);
            if (limits != null) {
                monitored.put(code, limits);
            }
        }
        PRESSURE_ALERTS.keySet().retainAll(monitored.keySet());
        monitored.forEach((code, limits) -> PRESSURE_ALERTS.compute(code, (key, previous) ->
                previous != null && previous.matches(limits)
                        ? previous : new Moto2Pressure.PressureAlert(limits)));
        boolean display = Moto2Waze.isBeelineConnected()
                && Moto2Settings.read(context, Moto2Settings.SHOW_PRESSURE)
                && codes(context).length > 0;
        if (PRESSURE_ALERTS.isEmpty() && !batteryMonitoring && !display) {
            stopBeelineScan();
            return;
        }
        if (beelineCallback != null) {
            return;
        }
        try {
            var manager = context.getSystemService(BluetoothManager.class);
            var adapter = manager == null ? null : manager.getAdapter();
            beelineScanner = adapter == null ? null : adapter.getBluetoothLeScanner();
            if (beelineScanner == null) {
                return;
            }
            beelineCallback = new ScanCallback() {
                @Override public void onScanResult(int type, ScanResult result) {
                    if (beelineCallback != this) {
                        return;
                    }
                    Moto2Pressure.Reading reading = sensorReading(result);
                    if (reading == null) {
                        return;
                    }
                    if (settings.getStringSet("codes", java.util.Collections.emptySet()).contains(reading.code())) {
                        remember(context, reading);
                    }
                    Moto2Pressure.PressureAlert pressure = PRESSURE_ALERTS.get(reading.code());
                    if (pressure != null) {
                        Moto2Pressure.PressureRange next = pressure.accept(reading.kpa(), result.getTimestampNanos());
                        if (next != null) {
                            boolean bar = settings.getBoolean(reading.code() + ".bar", false);
                            String value = String.format("%.2f %s", reading.kpa() * Moto2Pressure.factor(bar),
                                    bar ? "bar" : "psi");
                            Moto2TpmsAlerts.pressureChanged(context, reading.code(), next, value);
                        }
                    }
                }

                @Override public void onScanFailed(int errorCode) {
                    if (beelineCallback == this) {
                        stopBeelineScan();
                        MAIN.postDelayed(RETRY_BEELINE_SCAN, 30_000);
                    }
                }
            };
            beelineScanner.startScan(sensorFilter(), new ScanSettings.Builder()
                    .setScanMode(ScanSettings.SCAN_MODE_BALANCED).build(), beelineCallback);
        } catch (SecurityException | IllegalStateException error) {
            stopBeelineScan();
        }
    }

    static void resetAfterRestore() {
        stopBeelineScan();
        warned.clear();
        Moto2TpmsAlerts.clearBatteryWarnings();
    }

    private static void stopBeelineScan() {
        ScanCallback previous = beelineCallback;
        beelineCallback = null;
        PRESSURE_ALERTS.clear();
        if (previous != null) {
            try {
                beelineScanner.stopScan(previous);
            } catch (SecurityException | IllegalStateException ignored) {
                // Bluetooth or permission can change during a scan.
            }
        }
        beelineScanner = null;
    }

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences("moto2_tpms", Context.MODE_PRIVATE);
    }

    private static double[] thresholds(SharedPreferences settings, String code) {
        String saved = settings.getString(code + ".limits", null);
        if (saved == null) {
            return null;
        }
        String[] parts = saved.split(",");
        return new double[]{Double.parseDouble(parts[0]), Double.parseDouble(parts[1]),
                Double.parseDouble(parts[2])};
    }

    public static String[] codes(Context context) {
        return new TreeSet<>(prefs(context).getStringSet("codes", java.util.Collections.emptySet()))
                .toArray(new String[0]);
    }

    private static void remember(Context context, Moto2Pressure.Reading r) {
        prefs(context).edit().putString(r.code() + ".reading", r.kpa() + ","
                + r.celsius() + "," + r.volts() + "," + r.receivedAt()).apply();
        checkBattery(context, r);
    }

    private static Moto2Pressure.Reading latest(SharedPreferences settings, String code) {
        String[] parts = settings.getString(code + ".reading", "").split(",");
        if (parts.length != 4) return null;
        try {
            return new Moto2Pressure.Reading(code, Double.parseDouble(parts[0]), Integer.parseInt(parts[1]),
                    Double.parseDouble(parts[2]), Long.parseLong(parts[3]));
        } catch (NumberFormatException invalid) {
            return null;
        }
    }

    private static boolean low(SharedPreferences settings, Moto2Pressure.Reading reading) {
        return Math.round(reading.volts() * 100) <= settings.getInt(reading.code() + ".battery", -1);
    }

    private static void checkBattery(Context context, Moto2Pressure.Reading reading) {
        String code = reading.code();
        if (!low(prefs(context), reading)) {
            warned.remove(code);
        } else if (warned.add(code)) {
            Moto2TpmsAlerts.batteryLow(code, name(context, code) + String.format(" · %.2f V", reading.volts()));
        }
    }

    static String displayReading(Context context, String code, String name) {
        var settings = prefs(context);
        boolean bar = settings.getBoolean(code + ".bar", false);
        boolean fahrenheit = settings.getBoolean(code + ".fahrenheit", false);
        var reading = latest(settings, code);
        if (reading == null) return name + ": ---";
        long age = System.currentTimeMillis() - reading.receivedAt();
        String prefix = age < 0 || age > 300_000 ? "~" : "";
        return prefix + name + ": " + String.format(java.util.Locale.ROOT,
                (bar ? "%.2fbar" : "%.0fpsi") + " / %.0f%s / %.2fv",
                reading.kpa() * Moto2Pressure.factor(bar), reading.temperature(fahrenheit),
                fahrenheit ? "F" : "C", reading.volts());
    }

    public static String name(Context context, String code) {
        return prefs(context).getString(code + ".name", code);
    }

    public static View content(Context context, Activity activity, String code, Runnable refresh,
                               Rows rows) {
        if (code == null) {
            View add = rows.create(context, text(Moto2Strings.Text.TPMS_ADD));
            add.setOnClickListener(view -> addSensor(context, refresh));
            return add;
        }
        return new Detail(context, activity, code, refresh, rows);
    }

    private static String text(Moto2Strings.Text key) {
        return key.get();
    }

    private static void addSensor(Context context, Runnable refresh) {
        EditText codeField = field(context, text(Moto2Strings.Text.TPMS_CODE), "",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS);
        AlertDialog dialog = editor(context, text(Moto2Strings.Text.TPMS_ADD), codeField);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
            String code = Moto2Pressure.sensorCode(codeField.getText().toString());
            if (code == null) {
                codeField.setError(text(Moto2Strings.Text.TPMS_INVALID_CODE));
                return;
            }
            TreeSet<String> codes = new TreeSet<>(List.of(codes(context)));
            if (!codes.add(code)) {
                codeField.setError(text(Moto2Strings.Text.TPMS_DUPLICATE));
                return;
            }
            prefs(context).edit().putStringSet("codes", codes).apply();
            dialog.dismiss();
            refresh.run();
        });
    }

    private static EditText field(Context context, String hint, String value, int inputType) {
        EditText field = new EditText(context);
        field.setSingleLine();
        field.setInputType(inputType);
        field.setHint(hint);
        field.setText(value);
        return field;
    }

    private static AlertDialog editor(Context context, String title, View... fields) {
        LinearLayout content = new LinearLayout(context);
        content.setOrientation(LinearLayout.VERTICAL);
        int padding = Math.round(24 * context.getResources().getDisplayMetrics().density);
        content.setPaddingRelative(padding, 0, padding, 0);
        for (View field : fields) {
            content.addView(field);
        }
        var dialog = new AlertDialog.Builder(context).setTitle(title).setView(content)
                .setNegativeButton(android.R.string.cancel, null)
                .setPositiveButton(text(Moto2Strings.Text.TPMS_SAVE), null).create();
        dialog.getWindow().setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        dialog.show();
        return dialog;
    }

    private static final class Detail extends LinearLayout {
        private final Activity activity;
        private final String code;
        private final Runnable refresh;
        private final Rows rows;
        private final SharedPreferences prefs;
        private final View pressure;
        private final View temperature;
        private final View battery, batteryLimit;
        private final View updated;
        private final View rename;
        private final View pressureUnit;
        private final View temperatureUnit;
        private final View limits;
        private final View scanStatus;
        private final View notificationPermission;
        private BluetoothLeScanner scanner;
        private ScanCallback callback;

        Detail(Context context, Activity activity, String code, Runnable refresh, Rows rows) {
            super(context);
            this.activity = activity;
            this.code = code;
            this.refresh = refresh;
            this.rows = rows;
            prefs = prefs(context);
            setOrientation(VERTICAL);
            rows.subtitle(row(Moto2Strings.Text.TPMS_CODE, null), code);
            pressure = row(Moto2Strings.Text.TPMS_PRESSURE, null);
            temperature = row(Moto2Strings.Text.TPMS_TEMPERATURE, null);
            battery = row(Moto2Strings.Text.TPMS_BATTERY, null);
            updated = row(Moto2Strings.Text.TPMS_LAST_READING, null);
            scanStatus = row(Moto2Strings.Text.TPMS_BLUETOOTH, this::retry);
            rename = row(Moto2Strings.Text.TPMS_RENAME, this::rename);
            pressureUnit = row(Moto2Strings.Text.TPMS_PRESSURE_UNIT,
                    () -> chooseUnit("bar", "psi", "bar", Moto2Strings.Text.TPMS_PRESSURE_UNIT));
            temperatureUnit = row(Moto2Strings.Text.TPMS_TEMPERATURE_UNIT,
                    () -> chooseUnit("fahrenheit", "°C", "°F", Moto2Strings.Text.TPMS_TEMPERATURE_UNIT));
            batteryLimit = row(Moto2Strings.Text.TPMS_BATTERY_LIMIT, this::editBattery);
            limits = row(Moto2Strings.Text.TPMS_LIMITS, this::editLimits);
            notificationPermission = row(Moto2Strings.Text.TPMS_ALLOW_NOTIFICATIONS, () -> {
                if (activity != null) {
                    activity.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 0x5450);
                }
            });
            row(Moto2Strings.Text.TPMS_REMOVE, this::confirmRemove);
            update();
        }

        private View row(Moto2Strings.Text title, Runnable action) {
            View row = rows.create(getContext(), text(title));
            if (action != null) {
                row.setOnClickListener(view -> action.run());
            }
            addView(row, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT));
            return row;
        }

        @Override protected void onAttachedToWindow() {
            super.onAttachedToWindow();
            if (getWindowVisibility() == VISIBLE) {
                startScan();
            }
        }

        @Override protected void onDetachedFromWindow() {
            stopScan();
            super.onDetachedFromWindow();
        }

        @Override protected void onWindowVisibilityChanged(int visibility) {
            super.onWindowVisibilityChanged(visibility);
            if (visibility == VISIBLE && isAttachedToWindow()) {
                startScan();
            } else {
                stopScan();
            }
        }

        @Override public void onWindowFocusChanged(boolean hasFocus) {
            super.onWindowFocusChanged(hasFocus);
            if (hasFocus && isAttachedToWindow()) {
                updateNotificationPermission();
                Moto2Waze.refreshTpmsMonitoring();
                startScan();
            }
        }

        private boolean hasPermission() {
            return getContext().checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN)
                    == PackageManager.PERMISSION_GRANTED;
        }

        private void retry() {
            if (!hasPermission() && activity != null) {
                activity.requestPermissions(new String[]{Manifest.permission.BLUETOOTH_SCAN},
                        Moto2Waze.PERMISSION_REQUEST);
            } else {
                startScan();
            }
        }

        private void startScan() {
            if (callback != null) {
                return;
            }
            if (!hasPermission()) {
                showScanStatus(Moto2Strings.Text.ALLOW_BLUETOOTH);
                return;
            }
            try {
                var manager = getContext().getSystemService(BluetoothManager.class);
                var adapter = manager == null ? null : manager.getAdapter();
                scanner = adapter == null ? null : adapter.getBluetoothLeScanner();
                if (scanner == null) {
                    showScanStatus(Moto2Strings.Text.ENABLE_BLUETOOTH);
                    return;
                }
                callback = new ScanCallback() {
                    @Override public void onScanResult(int type, ScanResult result) {
                        if (callback != this) {
                            return;
                        }
                        Moto2Pressure.Reading next = sensorReading(result);
                        if (next != null && code.equals(next.code())) {
                            remember(getContext(), next);
                            showReading();
                        }
                    }

                    @Override public void onScanFailed(int errorCode) {
                        if (callback == this) {
                            stopScan();
                            showScanStatus(Moto2Strings.Text.SCAN_FAILED);
                        }
                    }
                };
                var settings = new ScanSettings.Builder()
                        .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build();
                scanner.startScan(sensorFilter(), settings, callback);
                scanStatus.setVisibility(GONE);
            } catch (SecurityException | IllegalStateException error) {
                stopScan();
                showScanStatus(Moto2Strings.Text.SCAN_FAILED);
            }
        }

        private void showScanStatus(Moto2Strings.Text message) {
            rows.subtitle(scanStatus, text(message));
            scanStatus.setVisibility(VISIBLE);
        }

        private void stopScan() {
            ScanCallback previous = callback;
            callback = null;
            if (previous != null) {
                try {
                    scanner.stopScan(previous);
                } catch (SecurityException | IllegalStateException ignored) {
                    // Permission or Bluetooth can change while the page is open.
                }
            }
            scanner = null;
        }

        private boolean setting(String key) {
            return prefs.getBoolean(code + "." + key, false);
        }

        private double pressureFactor() {
            return Moto2Pressure.factor(setting("bar"));
        }

        private String pressureLabel() {
            return setting("bar") ? "bar" : "psi";
        }

        private String temperatureLabel() {
            return setting("fahrenheit") ? "°F" : "°C";
        }

        private String formatPressure(double kpa) {
            double displayKpa = setting("bar") ? kpa : Math.round(kpa * 100) / 100.0;
            return String.format("%.2f %s", displayKpa * pressureFactor(), pressureLabel());
        }

        private void showReading() {
            Moto2Pressure.Reading reading = latest(prefs, code);
            String waiting = text(Moto2Strings.Text.TPMS_WAITING);
            if (reading == null) {
                rows.subtitle(pressure, waiting);
                rows.subtitle(temperature, waiting);
                rows.subtitle(battery, waiting);
                updated.setVisibility(GONE);
                return;
            }
            double kpa = reading.kpa();
            String value = formatPressure(kpa);
            double[] values = thresholds();
            if (values != null) {
                Moto2Strings.Text status = switch (Moto2Pressure.range(kpa, values)) {
                    case VERY_LOW -> Moto2Strings.Text.TPMS_VERY_LOW;
                    case SLIGHTLY_LOW -> Moto2Strings.Text.TPMS_SLIGHTLY_LOW;
                    case GOOD -> Moto2Strings.Text.TPMS_GOOD;
                    case VERY_HIGH -> Moto2Strings.Text.TPMS_HIGH;
                };
                value += " · " + text(status);
            }
            double degrees = reading.temperature(setting("fahrenheit"));
            rows.subtitle(pressure, value);
            rows.subtitle(temperature, String.format("%.1f %s", degrees, temperatureLabel()));
            rows.subtitle(battery, String.format("%.2f V", reading.volts())
                    + (low(prefs, reading) ? " · " + text(Moto2Strings.Text.TPMS_REPLACE) : ""));
            rows.subtitle(updated, DateFormat.getDateTimeInstance().format(new Date(reading.receivedAt())));
            updated.setVisibility(VISIBLE);
        }

        private void editBattery() {
            String key = code + ".battery";
            EditText input = field(getContext(), text(Moto2Strings.Text.TPMS_BATTERY_HINT),
                    prefs.contains(key) ? String.format(java.util.Locale.ROOT, "%.2f", prefs.getInt(key, 0) / 100.0) : "",
                    InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
            AlertDialog dialog = editor(getContext(), text(Moto2Strings.Text.TPMS_BATTERY_LIMIT), input);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
                String value = input.getText().toString().trim().replace(',', '.');
                if (value.isEmpty()) {
                    prefs.edit().remove(key).apply();
                } else {
                    if (!value.matches("[0-9](?:[.][0-9]{1,2})?") || Double.parseDouble(value) <= 0) {
                        input.setError(text(Moto2Strings.Text.TPMS_BATTERY_HINT));
                        return;
                    }
                    prefs.edit().putInt(key, (int) Math.round(Double.parseDouble(value) * 100)).apply();
                }
                warned.remove(code);
                var reading = latest(prefs, code);
                if (reading != null) checkBattery(getContext(), reading);
                Moto2Waze.refreshTpmsMonitoring();
                dialog.dismiss();
                update();
            });
        }

        private void update() {
            rows.subtitle(batteryLimit, prefs.contains(code + ".battery")
                    ? String.format("%.2f V", prefs.getInt(code + ".battery", 0) / 100.0)
                    : text(Moto2Strings.Text.TPMS_BATTERY_HINT));
            updateNotificationPermission();
            rows.subtitle(rename, name(getContext(), code));
            rows.subtitle(pressureUnit, pressureLabel());
            rows.subtitle(temperatureUnit, temperatureLabel());
            double[] values = thresholds();
            rows.subtitle(limits, values == null ? text(Moto2Strings.Text.TPMS_UNSET)
                    : String.format("%.2f / %.2f / %.2f %s", values[0] * pressureFactor(),
                            values[1] * pressureFactor(), values[2] * pressureFactor(), pressureLabel()));
            showReading();
        }

        private void updateNotificationPermission() {
            notificationPermission.setVisibility(activity != null && getContext().checkSelfPermission(
                    Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED ? VISIBLE : GONE);
        }

        private void rename() {
            EditText field = field(getContext(), text(Moto2Strings.Text.TPMS_NAME),
                    name(getContext(), code), InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
            AlertDialog dialog = editor(getContext(), text(Moto2Strings.Text.TPMS_RENAME), field);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
                String name = field.getText().toString().trim();
                if (name.isEmpty()) {
                    field.setError(text(Moto2Strings.Text.TPMS_NAME_REQUIRED));
                    return;
                }
                prefs.edit().putString(code + ".name", name).apply();
                dialog.dismiss();
                update();
                refresh.run();
            });
        }

        private void chooseUnit(String key, String first, String second, Moto2Strings.Text title) {
            new AlertDialog.Builder(getContext()).setTitle(text(title))
                    .setSingleChoiceItems(new String[]{first, second}, setting(key) ? 1 : 0, (dialog, index) -> {
                        prefs.edit().putBoolean(code + "." + key, index == 1).apply();
                        dialog.dismiss();
                        update();
                    }).setNegativeButton(android.R.string.cancel, null).show();
        }

        private double[] thresholds() {
            return Moto2Tpms.thresholds(prefs, code);
        }

        private void editLimits() {
            double[] old = thresholds();
            double factor = pressureFactor();
            var labels = new Moto2Strings.Text[]{Moto2Strings.Text.TPMS_SLIGHTLY_LOW_MIN,
                    Moto2Strings.Text.TPMS_GOOD_MIN, Moto2Strings.Text.TPMS_GOOD_MAX};
            var fields = new EditText[labels.length];
            var initial = new String[labels.length];
            var content = new View[labels.length * 2];
            for (int i = 0; i < labels.length; i++) {
                initial[i] = old == null ? "" : String.format("%.4f", old[i] * factor);
                var label = new android.widget.TextView(getContext());
                String caption = text(labels[i]) + " (" + pressureLabel() + ")";
                label.setText(caption);
                fields[i] = field(getContext(), pressureLabel(), initial[i],
                        InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
                fields[i].setContentDescription(caption);
                content[2 * i] = label;
                content[2 * i + 1] = fields[i];
            }
            AlertDialog dialog = editor(getContext(), text(Moto2Strings.Text.TPMS_LIMITS), content);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
                double[] values = new double[fields.length];
                for (int i = 0; i < fields.length; i++) {
                    String entered = fields[i].getText().toString().trim();
                    values[i] = old != null && entered.equals(initial[i]) ? old[i]
                            : Moto2Pressure.parseLimit(entered, factor);
                    if (!Double.isFinite(values[i]) || values[i] < 0) {
                        fields[i].setError(text(Moto2Strings.Text.TPMS_INVALID_LIMIT));
                        return;
                    }
                    if (!Moto2Pressure.inOrder(values, i)) {
                        fields[i].setError(text(Moto2Strings.Text.TPMS_LIMIT_ORDER));
                        return;
                    }
                }
                prefs.edit().putString(code + ".limits", values[0] + "," + values[1] + "," + values[2]).apply();
                Moto2Waze.refreshTpmsMonitoring();
                dialog.dismiss();
                update();
            });
        }

        private void confirmRemove() {
            new AlertDialog.Builder(getContext()).setTitle(text(Moto2Strings.Text.TPMS_REMOVE))
                    .setMessage(name(getContext(), code) + " (" + code + ")")
                    .setNegativeButton(android.R.string.cancel, null)
                    .setPositiveButton(text(Moto2Strings.Text.TPMS_REMOVE), (dialog, button) -> {
                        TreeSet<String> saved = new TreeSet<>(List.of(codes(getContext())));
                        saved.remove(code);
                        prefs.edit().putStringSet("codes", saved).remove(code + ".name")
                                .remove(code + ".bar").remove(code + ".fahrenheit").remove(code + ".limits")
                                .remove(code + ".battery").remove(code + ".reading").apply();
                        stopScan();
                        warned.remove(code);
                        Moto2Waze.refreshTpmsMonitoring();
                        if (activity != null) {
                            activity.onBackPressed();
                        }
                        refresh.run();
                    }).show();
        }
    }

    private Moto2Tpms() {}
}
