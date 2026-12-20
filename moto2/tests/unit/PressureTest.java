import org.junit.Test;
import static org.junit.Assert.*;

public class PressureTest {
    private static final long SECOND = 1_000_000_000L;
    private final double[] limits = {150, 200, 300};
    private final Moto2Pressure.PressureAlert alert = new Moto2Pressure.PressureAlert(limits);

    @Test public void TPM01_normalizeAndRejectInvalidCodes() {
        assertEquals("00AFB9", Moto2Pressure.sensorCode(" 00afb9 "));
        for (String value : new String[]{"", "ABC12", "0000000", "00XX11", "FF 010"}) {
            assertNull(Moto2Pressure.sensorCode(value));
        }
    }

    @Test public void TPM02_decodeUnsignedBytesAndSensorOrder() {
        byte[] data = new byte[15];
        data[0] = (byte) 180;
        data[1] = (byte) 128;
        data[2] = (byte) 130;
        data[12] = (byte) 0xff;
        data[13] = 2;
        data[14] = (byte) 0xab;
        var reading = Moto2Pressure.decode(data, 12345);
        assertEquals("AB02FF", reading.code());
        assertEquals(402.432, reading.kpa(), 1e-9);
        assertEquals(75, reading.celsius());
        assertEquals(3.02, reading.volts(), 1e-9);
        assertEquals(12345, reading.receivedAt());
    }

    @Test public void TPM02_missingAndShortPackets() {
        assertNull(Moto2Pressure.decode(null, 1));
        for (int i = 0; i < 15; i++) assertNull(Moto2Pressure.decode(new byte[i], 1));
        assertEquals(-55, Moto2Pressure.decode(new byte[16], 1).celsius());
    }

    @Test public void TPM03_displayUnits() {
        var reading = new Moto2Pressure.Reading("112233", 200, -10, 3, 1);
        assertEquals(-10, reading.temperature(false), 0);
        assertEquals(14, reading.temperature(true), 1e-9);
        assertEquals(2, reading.kpa() * Moto2Pressure.factor(true), 1e-9);
        assertEquals(29, reading.kpa() * Moto2Pressure.factor(false), 1e-9);
    }

    @Test public void TPM04_limitInputAndOrdering() {
        assertEquals(250, Moto2Pressure.parseLimit("2,5", Moto2Pressure.factor(true)), 1e-9);
        assertEquals(100, Moto2Pressure.parseLimit("14.5", Moto2Pressure.factor(false)), 1e-9);
        assertEquals(0, Moto2Pressure.parseLimit("0", .01), 0);
        for (String value : new String[]{"", "2,3.4", "NaN", "Infinity", "-1", "1e308"}) {
            assertTrue(value, Double.isNaN(Moto2Pressure.parseLimit(value, .01)));
        }
        assertTrue(Moto2Pressure.inOrder(limits, 0));
        assertTrue(Moto2Pressure.inOrder(limits, 2));
        assertFalse(Moto2Pressure.inOrder(new double[]{0, 0, 1}, 1));
        assertFalse(Moto2Pressure.inOrder(new double[]{0, 5, 4}, 2));
    }

    @Test public void TPM04_exactThresholds() {
        assertEquals(Moto2Pressure.PressureRange.VERY_LOW, Moto2Pressure.range(Math.nextDown(150d), limits));
        assertEquals(Moto2Pressure.PressureRange.SLIGHTLY_LOW, Moto2Pressure.range(150, limits));
        assertEquals(Moto2Pressure.PressureRange.SLIGHTLY_LOW, Moto2Pressure.range(Math.nextDown(200d), limits));
        assertEquals(Moto2Pressure.PressureRange.GOOD, Moto2Pressure.range(200, limits));
        assertEquals(Moto2Pressure.PressureRange.GOOD, Moto2Pressure.range(300, limits));
        assertEquals(Moto2Pressure.PressureRange.VERY_HIGH, Moto2Pressure.range(Math.nextUp(300d), limits));
    }

    @Test public void TPM05_onlyReuseStateForSameLimits() {
        assertTrue(alert.matches(new double[]{150, 200, 300}));
        limits[0] = 100;
        assertFalse(alert.matches(limits));
    }

    @Test public void TPM06_confirmOnceRecoverImmediatelyAndRearm() {
        assertNull(alert.accept(180, 0));
        assertNull(alert.accept(179, SECOND - 1));
        assertEquals(Moto2Pressure.PressureRange.SLIGHTLY_LOW, alert.accept(170, SECOND));
        assertNull(alert.accept(175, 2 * SECOND));
        assertEquals(Moto2Pressure.PressureRange.GOOD, alert.accept(200, 2 * SECOND + 1));
        assertNull(alert.accept(180, 3 * SECOND));
        assertEquals(Moto2Pressure.PressureRange.SLIGHTLY_LOW, alert.accept(180, 4 * SECOND));
    }

    @Test public void TPM06_eachCandidateNeedsItsOwnFullSecond() {
        assertNull(alert.accept(100, 0));
        assertNull(alert.accept(260, SECOND - 1));
        assertNull(alert.accept(100, SECOND));
        assertNull(alert.accept(350, SECOND + 1));
        assertNull(alert.accept(351, 2 * SECOND));
        assertNull(alert.accept(352, 2 * SECOND + 1));
        assertNull(alert.accept(100, 3 * SECOND));
        assertNull(alert.accept(110, 4 * SECOND - 1));
        assertEquals(Moto2Pressure.PressureRange.VERY_LOW, alert.accept(110, 4 * SECOND));
    }

    @Test public void TPM06_highClearsSlightlyLowImmediatelyAndRearms() {
        assertNull(alert.accept(180, 0));
        assertEquals(Moto2Pressure.PressureRange.SLIGHTLY_LOW, alert.accept(180, SECOND));
        assertEquals(Moto2Pressure.PressureRange.GOOD, alert.accept(301, SECOND + 1));
        assertNull(alert.accept(350, 3 * SECOND));
        assertNull(alert.accept(180, 4 * SECOND));
        assertEquals(Moto2Pressure.PressureRange.SLIGHTLY_LOW, alert.accept(180, 5 * SECOND));
    }

    @Test public void TPM07_twoSensorsConfirmIndependently() {
        var rear = new Moto2Pressure.PressureAlert(limits);
        assertNull(alert.accept(120, 0));
        assertNull(rear.accept(350, SECOND));
        assertEquals(Moto2Pressure.PressureRange.VERY_LOW, alert.accept(130, SECOND));
        assertNull(rear.accept(340, 2 * SECOND));
        assertNull(rear.accept(120, 3 * SECOND));
        assertEquals(Moto2Pressure.PressureRange.VERY_LOW, rear.accept(130, 4 * SECOND));
    }

    @Test public void TPM08_groupUntilAcknowledgedAndRestartAfterwards() {
        var group = new Moto2Pressure.Emergencies();
        assertFalse(group.active());
        assertFalse(group.update("B", Moto2Pressure.PressureRange.VERY_HIGH, "rear high"));
        assertFalse(group.active());
        assertTrue(group.update("A", Moto2Pressure.PressureRange.VERY_LOW, "front low"));
        assertFalse(group.update("A", Moto2Pressure.PressureRange.VERY_HIGH, "front high"));
        assertEquals("front low", group.message());
        assertFalse(group.update("B", Moto2Pressure.PressureRange.VERY_LOW, "rear low"));
        assertFalse(group.update("A", Moto2Pressure.PressureRange.GOOD, null));
        assertFalse(group.update("B", Moto2Pressure.PressureRange.SLIGHTLY_LOW, null));
        assertEquals("front low\n\nrear low", group.message());
        assertTrue(group.active());
        group.acknowledge();
        assertFalse(group.active());
        assertEquals("", group.message());
        assertTrue(group.update("B", Moto2Pressure.PressureRange.VERY_LOW, "rear low"));
    }
}
