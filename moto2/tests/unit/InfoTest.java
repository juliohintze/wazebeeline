import java.util.Map;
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

    @Test @SuppressWarnings("unchecked")
    public void NAV10_TPM03_TPM05_DBG02_pressureAndDisabledPages() throws Exception {
        var field = Moto2Tpms.class.getDeclaredField("LATEST_READINGS");
        field.setAccessible(true);
        var readings = (Map<String, Moto2Pressure.Reading>)field.get(null);
        var sensors = store.values.computeIfAbsent("moto2_tpms", k -> new java.util.HashMap<>());
        sensors.put("codes", Set.of("ABC123", "ABC456"));
        sensors.put("ABC123.name", "Frente");
        sensors.put("ABC123.bar", true);
        try {
            info.move(store, -1);
            assertEquals("Frente:--bar", info.text(store, 0));
            readings.put("ABC123", new Moto2Pressure.Reading("ABC123", 200, 20, 3, System.currentTimeMillis()));
            assertEquals("Frente:2.00bar", info.text(store, 1000));
            assertEquals("ABC456:--psi", info.text(store, 3000));
            readings.put("ABC123", new Moto2Pressure.Reading("ABC123", 200, 20, 3, 1));
            assertEquals("Frente:--bar", info.text(store, 6000));
            var prefs = store.values.get("moto2_settings");
            prefs.put("show_pressure", false);
            prefs.put("show_street", false);
            assertFalse(info.allDisabled(store));
            assertFalse(info.text(store, 7000).isEmpty());
            prefs.put("show_clock", false);
            assertTrue(info.allDisabled(store));
            assertEquals("", info.text(store, 8000));
        } finally {
            readings.remove("ABC123");
        }
    }
}
