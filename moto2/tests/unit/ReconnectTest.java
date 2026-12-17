import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import org.junit.Test;
import static org.junit.Assert.*;

public class ReconnectTest {
    private final Moto2Reconnect policy = new Moto2Reconnect();

    private String next(String selected, String last, boolean service, String... devices) {
        return Moto2Reconnect.next(new ArrayList<>(List.of(devices)), selected, last, service,
                Comparator.naturalOrder());
    }

    @Test public void CON02_manualHasThreeAttemptsAndAutomaticHasOne() {
        assertEquals(3, Moto2Reconnect.attempts(false));
        assertEquals(1, Moto2Reconnect.attempts(true));
        assertEquals(1000, Moto2Reconnect.manualRetryDelay(false));
        assertEquals(5000, Moto2Reconnect.manualRetryDelay(true));
    }

    @Test public void CON03_explicitPauseSurvivesBluetoothResetUntilResumed() {
        policy.pause();
        policy.resetDelay();
        assertFalse(policy.canStart(true, true, false, false, false));
        policy.resume();
        assertTrue(policy.canStart(true, false, false, false, false));
    }

    @Test public void CON04_doNotCompeteWithExistingSessionOrPairing() {
        assertFalse(policy.canStart(false, false, false, false, false));
        assertFalse(policy.canStart(true, true, true, false, false));
        assertFalse(policy.canStart(true, true, false, true, false));
        assertFalse(policy.canStart(true, true, false, false, true));
        assertTrue(policy.canStart(false, true, false, false, false));
    }

    @Test public void CON04_rotateSortedAddressesAndWrap() {
        assertNull(next(null, null, false));
        assertEquals("A", next(null, null, false, "C", "B", "A"));
        assertEquals("B", next("A", "A", false, "C", "B", "A"));
        assertEquals("C", next("B", null, false, "C", "B", "A"));
        assertEquals("A", next("C", null, false, "C", "B", "A"));
        assertEquals("A", next("missing", null, false, "B", "A"));
    }

    @Test public void CON04_servicePrefersLastDeviceOnlyWhilePaired() {
        assertEquals("B", next("B", "B", true, "C", "B", "A"));
        assertEquals("C", next("A", "B", true, "C", "A"));
        assertNull(next("B", "B", true));
    }

    @Test public void CON04_backoffCapsAtOneMinuteAndResets() {
        assertEquals(5000, policy.delay(true));
        for (long expected : new long[]{10000, 20000, 40000, 60000, 60000}) {
            policy.failed();
            assertEquals(expected, policy.delay(true));
            assertEquals(5000, policy.delay(false));
        }
        policy.resetDelay();
        assertEquals(5000, policy.delay(true));
    }

    @Test public void CON05_onlyWaitForKnownOrSoleDeviceWithService() {
        assertTrue(Moto2Reconnect.waitForDevice(true, true, true, () -> 2));
        assertTrue(Moto2Reconnect.waitForDevice(true, true, false, () -> 1));
        assertFalse(Moto2Reconnect.waitForDevice(true, true, false, () -> 2));
        assertFalse(Moto2Reconnect.waitForDevice(true, false, true, () -> 1));
        assertFalse(Moto2Reconnect.waitForDevice(false, true, true, () -> 1));
    }
}
