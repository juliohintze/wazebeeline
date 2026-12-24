import java.util.Set;
import org.junit.Test;
import static org.junit.Assert.*;

public class InfoTest {
    private final BackupTest.Store store = new BackupTest.Store();
    private final Moto2Info info = new Moto2Info();

    @Test public void NAV10_DST03_DST04_scrollTimingAndCancellation() {
        var handler = new android.os.Handler(null);
        var frames = new java.util.ArrayList<String>();
        var scroll = new Moto2TextScroll(handler, frames::add);
        long start = android.os.SystemClock.now;
        try {
            String label = "123456789012345678";
            scroll.show(label);
            assertEquals("123456789012345", frames.get(0));
            android.os.SystemClock.now = start + 1000;
            scroll.show(label);
            assertEquals(1, frames.size());
            android.os.SystemClock.now = start + 2000;
            assertEquals(1, handler.fireDelay(2000));
            assertEquals("234567890123456", frames.get(1));
            android.os.SystemClock.now += 500;
            assertEquals(1, handler.fireDelay(500));
            assertEquals("345678901234567", frames.get(2));
            android.os.SystemClock.now += 500;
            assertEquals(1, handler.fireDelay(500));
            assertEquals("456789012345678", frames.get(3));
            android.os.SystemClock.now += 2000;
            assertEquals(1, handler.fireDelay(2000));
            assertEquals(frames.get(0), frames.get(4));
            scroll.show("123456789012345");
            assertFalse(handler.hasCallbacks(scroll));
            scroll.show("1234567890123456");
            assertEquals(4000, Moto2TextScroll.cycleMillis("1234567890123456"));
            scroll.stop();
            assertFalse(handler.hasCallbacks(scroll));
        } finally {
            android.os.SystemClock.now = start;
        }
    }

    @Test public void NAV10_NAV04_DST03_clockAndStreet() {
        try {
            Moto2Waze.onRemainingMinutes(20, "9:05");
            assertTrue(info.text(store, 0).matches("[0-9]{2}:[0-9]{2} - 09:05"));
            Moto2Waze.onRemainingMinutes(-1, "");
            assertEquals(5, info.text(store, 1).length());
            info.move(store, -1);
            Moto2Waze.onCurrentStreet(null);
            assertEquals("---", info.text(store, 0));
            Moto2Waze.onCurrentStreet("Avenida das Nações Unidas");
            assertEquals("Av. das Nacoes Unidas", info.text(store, 0));
            Moto2Waze.onCurrentStreet("Rua São João");
            assertEquals("Rua Sao Joao", info.text(store, 11000));
            info.move(store, 1);
            assertEquals(5, info.text(store, 12000).length());
        } finally {
            Moto2Waze.onCurrentStreet("");
            Moto2Waze.onRemainingMinutes(-1, "");
        }
    }

    @Test public void TPM09_TPM05_thresholdAndPendingDialog() throws Exception {
        var sensors = store.values.computeIfAbsent("moto2_tpms", k -> new java.util.HashMap<>());
        var check = Moto2Tpms.class.getDeclaredMethod("checkBattery", android.content.Context.class,
                Moto2Pressure.Reading.class);
        check.setAccessible(true);
        var field = Moto2TpmsAlerts.class.getDeclaredField("BATTERY_WARNINGS");
        field.setAccessible(true);
        var pending = (java.util.Map<?, ?>) field.get(null);
        var limit = new Moto2Pressure.Reading("ABC123", 200, 20, 2.50, 1);
        var above = new Moto2Pressure.Reading("ABC123", 200, 20, 2.51, 2);
        try {
            check.invoke(null, store, limit);
            sensors.put("ABC123.battery", 250);
            check.invoke(null, store, above);
            assertTrue(pending.isEmpty());
            check.invoke(null, store, limit);
            assertTrue(pending.containsKey("ABC123"));
            sensors.put("ABC456.battery", 250);
            check.invoke(null, store, new Moto2Pressure.Reading("ABC456", 200, 20, 2.49, 3));
            assertEquals(2, pending.size());
            assertFalse(Moto2TpmsAlerts.emergencyActive());
            Moto2TpmsAlerts.clearBatteryWarnings();
            check.invoke(null, store, limit);
            assertTrue(pending.isEmpty());
            check.invoke(null, store, above);
            check.invoke(null, store, limit);
            assertEquals(1, pending.size());
        } finally {
            Moto2Tpms.resetAfterRestore();
        }
    }

    @Test public void NAV10_TPM03_TPM05_DBG02_pressureAndDisabledPages() {
        var sensors = store.values.computeIfAbsent("moto2_tpms", k -> new java.util.HashMap<>());
        sensors.put("codes", Set.of("ABC123", "ABC456"));
        sensors.put("ABC123.name", "Dianteiro");
        sensors.put("ABC456.name", "Traseiro");
        sensors.put("ABC123.bar", true);
        sensors.put("ABC123.fahrenheit", true);
        info.move(store, -1);
        assertEquals("Traseiro: ---", info.text(store, 0));
        sensors.put("ABC456.reading", "276,43,3,1");
        assertEquals("~Traseiro: 40psi / 43C / 3.00v", info.text(store, 6000));
        info.move(store, -1);
        sensors.put("ABC123.reading", "200,20,2.5," + System.currentTimeMillis());
        assertEquals("Dianteiro: 2.00bar / 68F / 2.50v", info.text(store, 9000));
        assertEquals(info.text(store, 9000), info.text(store, 30000));
        sensors.put("ABC123.reading", "bad,20,3,1");
        assertEquals("Dianteiro: ---", info.text(store, 30001));
        info.move(store, 1);
        assertTrue(info.text(store, 30002).startsWith("~Traseiro"));
        var prefs = store.values.get("moto2_settings");
        prefs.put("show_pressure", false);
        prefs.put("show_street", false);
        assertFalse(info.allDisabled(store));
        assertFalse(info.text(store, 31000).isEmpty());
        prefs.put("show_clock", false);
        assertTrue(info.allDisabled(store));
        assertEquals("", info.text(store, 32000));
    }
}
