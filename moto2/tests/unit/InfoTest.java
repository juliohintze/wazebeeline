import java.util.Map;
import java.util.Set;
import org.junit.Test;
import static org.junit.Assert.*;

public class InfoTest {
    private final BackupTest.Store store = new BackupTest.Store();
    private final Moto2Info info = new Moto2Info();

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
            assertEquals("Av. das Nacoes ", info.text(store, 0));
            assertEquals("Av. das Nacoes ", info.text(store, 1999));
            assertEquals("v. das Nacoes U", info.text(store, 2000));
            assertEquals("s Nacoes Unidas", info.text(store, 8000));
            assertEquals("Av. das Nacoes ", info.text(store, 9000));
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
