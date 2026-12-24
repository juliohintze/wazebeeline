import android.content.Context;
import android.content.SharedPreferences;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.junit.Test;
import static org.junit.Assert.*;

public class BackupTest {
    private static final String SAMPLE = "M2_MQkxCTAJNDY2ODAxMjc2MjE2Nzc3MTEzNgpBQkMxMjMJVUc1bGRTQjBjc09oY3cJMQkwCTEwMC4wLDE1MC4wLDI1MC4w";
    private static final String EMPTY = "M2_MQkwCTAJMA";

    static class Store extends Context {
        final Map<String, Map<String, Object>> values = new HashMap<>();
        String fail;
        int commits;
        int interruptAfter;
        boolean scanGranted;

        @Override public int checkSelfPermission(String permission) {
            assertEquals("android.permission.BLUETOOTH_SCAN", permission);
            return scanGranted ? 0 : -1;
        }

        @Override public <T> T getSystemService(Class<T> type) {
            return type == android.bluetooth.BluetoothManager.class ? null : super.getSystemService(type);
        }

        @Override public SharedPreferences getSharedPreferences(String group, int mode) {
            var saved = values.computeIfAbsent(group, k -> new HashMap<>());
            var pending = new HashMap<String, Object>();
            return (SharedPreferences) Proxy.newProxyInstance(getClass().getClassLoader(),
                    new Class[]{SharedPreferences.class, SharedPreferences.Editor.class}, (proxy, method, args) -> {
                switch (method.getName()) {
                    case "edit": pending.clear(); pending.putAll(saved); return proxy;
                    case "contains": return saved.containsKey(args[0]);
                    case "getInt": case "getString": case "getLong": case "getStringSet": case "getBoolean":
                        return saved.getOrDefault(args[0], args[1]);
                    case "putInt": case "putString": case "putLong": case "putStringSet": case "putBoolean":
                        pending.put((String)args[0], args[1]); return proxy;
                    case "remove": pending.remove(args[0]); return proxy;
                    case "commit":
                        commits++;
                        saved.clear();
                        saved.putAll(pending);
                        if (commits == interruptAfter) throw new SimulatedProcessExit();
                        if (group.equals(fail)) { fail = null; return false; }
                        return true;
                    default: throw new AssertionError(method);
                }
            });
        }
    }

    private static class SimulatedProcessExit extends Error {}
    private final Store store = new Store();
    private final Moto2Backup backup = new Moto2Backup(store);
    private static String expected(String token) { return "H_" + Moto2Backup.digest(token); }

    @Test public void APK03_receiverBlocksRestoreOnTrip() throws Exception {
        var receiverField = Moto2Waze.class.getDeclaredField("diagnosticReceiver");
        receiverField.setAccessible(true);
        var receiver = (android.content.BroadcastReceiver)receiverField.get(null);
        var trip = Moto2Waze.class.getDeclaredField("tripStartMillis");
        trip.setAccessible(true);
        long original = trip.getLong(null);
        var intent = new android.content.Intent();
        intent.action = Moto2Backup.RESTORE;
        try {
            trip.setLong(null, 123);
            receiver.onReceive(store, intent);
            assertEquals(0, receiver.code);
            assertTrue(receiver.message.contains("Navigation"));
            assertEquals(0, store.commits);
        } finally {
            trip.setLong(null, original);
        }
    }

    @Test public void APK03_TPM07_receiverBlocksRestoreOnEmergency() throws Exception {
        var receiverField = Moto2Waze.class.getDeclaredField("diagnosticReceiver");
        receiverField.setAccessible(true);
        var receiver = (android.content.BroadcastReceiver)receiverField.get(null);
        var alerts = Moto2TpmsAlerts.class.getDeclaredField("EMERGENCIES");
        alerts.setAccessible(true);
        var pending = (Moto2Pressure.Emergencies)alerts.get(null);
        var intent = new android.content.Intent();
        intent.action = Moto2Backup.RESTORE;
        try {
            pending.update("ABC123", Moto2Pressure.PressureRange.VERY_LOW, "test");
            receiver.onReceive(store, intent);
            assertEquals(0, receiver.code);
            assertTrue(receiver.message.contains("emergency"));
            assertEquals(0, store.commits);
        } finally {
            pending.acknowledge();
        }
    }

    @Test public void APK03_UI03_TPM04_VIA02_roundTrip() {
        assertEquals(EMPTY, backup.snapshot(0));
        double total = backup.restore(SAMPLE, expected(EMPTY), 0);
        assertEquals(12345.75, total, 0);
        assertEquals(SAMPLE, new Moto2Backup(store).snapshot(total));
        assertEquals("Pneu trás", store.values.get("moto2_tpms").get("ABC123.name"));
        assertEquals(true, store.values.get("moto2_settings").get("auto_connect"));
        assertEquals(Double.doubleToLongBits(total), store.values.get("moto2_mileage").get(Moto2Backup.DISTANCE));
        assertEquals(0, backup.restore(EMPTY, expected(SAMPLE), total), 0);
        assertFalse(store.values.get("moto2_tpms").containsKey("ABC123.limits"));
    }

    @Test public void APK03_TPM09_batteryRollbackAndLegacyDefault() {
        double total = backup.restore(SAMPLE, expected(EMPTY), 0);
        var prefs = store.values.get("moto2_tpms");
        prefs.put("ABC123.battery", 250);
        String token = backup.snapshot(total);
        assertNotEquals(SAMPLE, token);
        prefs.put("ABC123.reading", "200,20,2.5,1");
        assertEquals(token, backup.snapshot(total));
        store.fail = "moto2_settings";
        assertThrows(IllegalStateException.class, () -> backup.restore(EMPTY, expected(token), total));
        assertEquals(token, backup.snapshot(total));
        backup.restore(SAMPLE, expected(token), total);
        assertFalse(prefs.containsKey("ABC123.battery"));
        assertFalse(prefs.containsKey("ABC123.reading"));
        backup.restore(token, expected(SAMPLE), total);
        assertEquals(250, prefs.get("ABC123.battery"));
    }

    @Test public void APK03_TPM09_TPM04_rejectBeforeWriting() {
        for (String raw : List.of("1\t1\t0\t0\nABC123\t\t0\t0\t\t0",
                "1\t1\t0\t0\nABC123\t\t0\t0\t\t1000", "1\t1\t0\t0\nABC123\t\t0\t0\t\t2.5",
                "2\t1\t0\t0\t0\t2\t0", "2\t1\t0\t0\t1\t1\t1", "2\t1\t0\t0", "1\t1\t0\t-1", "1\t1\t0\t9218868437227405312",
                "1\t1\t0\t0\nABC123\t\t1\t0\t1,NaN,3", "1\t1\t0\t0\nABC123\t\t1\t0\t3,2,1",
                "1\t1\t0\t0\ninvalid\t\t0\t0\t", "1\t1\t0\t0\nABC123\t\t0\t0\t\nABC123\t\t0\t0\t")) {
            String token = "M2_" + Base64.getUrlEncoder().withoutPadding()
                    .encodeToString(raw.getBytes(StandardCharsets.UTF_8));
            assertThrows(IllegalArgumentException.class, () -> backup.restore(token, expected(EMPTY), 0));
        }
        assertThrows(IllegalArgumentException.class, () -> backup.restore(SAMPLE, expected(EMPTY), 12));
        assertEquals(0, store.commits);
    }

    @Test public void APK03_NAV10_displayFlagsAndLegacyRollback() {
        var prefs = store.values.get("moto2_settings");
        for (int mask = 0; mask < 8; mask++) {
            prefs.put("show_clock", (mask & 1) != 0);
            prefs.put("show_street", (mask & 2) != 0);
            prefs.put("show_pressure", (mask & 4) != 0);
            String token = backup.snapshot(0);
            store.fail = "moto2_settings";
            assertThrows(IllegalStateException.class, () -> backup.restore(EMPTY, expected(token), 0));
            assertEquals(token, backup.snapshot(0));
            backup.restore(EMPTY, expected(token), 0);
            assertEquals(EMPTY, backup.snapshot(0));
            backup.restore(token, expected(EMPTY), 0);
            assertEquals(token, new Moto2Backup(store).snapshot(0));
        }
    }

    @Test public void APK03_restoreRollsBackOnFailure() {
        for (String group : List.of("moto2_tpms", "moto2_mileage", "moto2_settings")) {
            store.fail = group;
            assertThrows(IllegalStateException.class, () -> backup.restore(SAMPLE, expected(EMPTY), 0));
            assertEquals(EMPTY, backup.snapshot(0));
            assertEquals(0L, store.values.get("moto2_mileage").get(Moto2Backup.DISTANCE));
            assertTrue(store.values.get("moto2_restore_journal").isEmpty());
        }
    }

    @Test public void APK03_restartAtEachRestoreCommitBoundary() {
        for (int step = 1; step <= 5; step++) {
            var disk = new Store();
            var original = new Moto2Backup(disk);
            double total = original.restore(SAMPLE, expected(EMPTY), 0);
            disk.interruptAfter = disk.commits + step;
            assertThrows(SimulatedProcessExit.class, () -> original.restore(EMPTY, expected(SAMPLE), total));
            var restart = new Moto2Backup(disk);
            restart.recover();
            long bits = (long)disk.values.get("moto2_mileage").get(Moto2Backup.DISTANCE);
            assertEquals(step < 5 ? SAMPLE : EMPTY, restart.snapshot(Double.longBitsToDouble(bits)));
            assertTrue(disk.values.get("moto2_restore_journal").isEmpty());
            int commits = disk.commits;
            restart.recover();
            assertEquals(commits, disk.commits);
        }
    }

    @Test @SuppressWarnings("unchecked")
    public void TPM05_TPM06_monitorOnlyConfiguredSensorsAndResetOnChanges() throws Exception {
        var field = Moto2Tpms.class.getDeclaredField("PRESSURE_ALERTS");
        field.setAccessible(true);
        var alerts = (Map<String, Moto2Pressure.PressureAlert>)field.get(null);
        var prefs = store.values.get("moto2_tpms");
        prefs.put("codes", Set.of("ABC123", "ABC456"));
        prefs.put("ABC123.limits", "100,150,250");
        try {
            Moto2Tpms.updateAlertScan(store, true);
            assertTrue(alerts.isEmpty());
            store.scanGranted = true;
            Moto2Tpms.updateAlertScan(store, true);
            assertEquals(Set.of("ABC123"), alerts.keySet());
            assertNull(alerts.get("ABC123").accept(50, 0));
            Moto2Tpms.updateAlertScan(store, true);
            assertEquals(Moto2Pressure.PressureRange.VERY_LOW,
                    alerts.get("ABC123").accept(50, 1_000_000_000L));
            prefs.put("ABC123.limits", "110,160,260");
            Moto2Tpms.updateAlertScan(store, true);
            assertNull(alerts.get("ABC123").accept(50, 2_000_000_000L));
            assertEquals(Moto2Pressure.PressureRange.VERY_LOW,
                    alerts.get("ABC123").accept(50, 3_000_000_000L));
            prefs.put("codes", Set.of("ABC456"));
            prefs.put("ABC456.limits", "100,150,250");
            Moto2Tpms.updateAlertScan(store, true);
            assertEquals(Set.of("ABC456"), alerts.keySet());
            store.scanGranted = false;
            Moto2Tpms.updateAlertScan(store, true);
            assertTrue(alerts.isEmpty());
        } finally {
            Moto2Tpms.updateAlertScan(store, false);
        }
    }

    @Test public void APK03_failedJournalWriteNeverReplacesPreferences() {
        double total = backup.restore(SAMPLE, expected(EMPTY), 0);
        int before = store.commits;
        store.fail = "moto2_restore_journal";
        assertThrows(IllegalStateException.class, () -> backup.restore(EMPTY, expected(SAMPLE), total));
        assertEquals(before + 1, store.commits);
        assertEquals(SAMPLE, backup.snapshot(total));
        assertEquals(Double.doubleToLongBits(total), store.values.get("moto2_mileage").get(Moto2Backup.DISTANCE));
    }

    @Test public void APK03_storageFailureDuringRecoveryPreservesUndoAndBlocksAnotherRestore() {
        for (String group : List.of("moto2_tpms", "moto2_mileage", "moto2_settings")) {
            var disk = new Store();
            var session = new Moto2Backup(disk);
            var journal = disk.values.get("moto2_restore_journal");
            journal.put("before_restore", SAMPLE);
            disk.fail = group;
            assertThrows(IllegalStateException.class, session::recover);
            assertEquals(SAMPLE, journal.get("before_restore"));
            int commits = disk.commits;
            assertThrows(IllegalStateException.class, () -> session.restore(EMPTY, expected(EMPTY), 0));
            assertEquals(commits, disk.commits);
            var restart = new Moto2Backup(disk);
            restart.recover();
            assertTrue(journal.isEmpty());
            long bits = (long)disk.values.get("moto2_mileage").get(Moto2Backup.DISTANCE);
            assertEquals(SAMPLE, restart.snapshot(Double.longBitsToDouble(bits)));
        }
    }

    @Test public void APK03_interruptedRestoreIsRecoveredOnce() {
        store.values.get("moto2_restore_journal").put("before_restore", SAMPLE);
        new Moto2Backup(store).recover();
        assertEquals(SAMPLE, backup.snapshot(12345.75));
        int commits = store.commits;
        new Moto2Backup(store).recover();
        assertEquals(commits, store.commits);
    }
}
