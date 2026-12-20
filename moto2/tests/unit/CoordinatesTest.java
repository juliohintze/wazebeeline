import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import org.junit.Test;
import static org.junit.Assert.*;

public class CoordinatesTest {
    @Test public void MAP07_selectedPointsUseLatitudeFirstAcrossLocales() {
        Locale before = Locale.getDefault(Locale.Category.FORMAT);
        var clips = new ArrayList<String>();
        try {
            Locale.setDefault(Locale.Category.FORMAT, Locale.forLanguageTag("pt-BR"));
            assertTrue(Moto2Coordinates.copy(-23550520, -46633308, clips::add));
            assertTrue(Moto2Coordinates.copy(1, -1, clips::add));
            assertTrue(Moto2Coordinates.copy(-90000000, 180000000, clips::add));
            assertTrue(Moto2Coordinates.copy(0, 0, clips::add));
            assertEquals(List.of("-23.550520, -46.633308", "0.000001, -0.000001",
                    "-90.000000, 180.000000", "0.000000, 0.000000"), clips);
        } finally {
            Locale.setDefault(Locale.Category.FORMAT, before);
        }
    }

    @Test public void MAP07_invalidOrDeniedCopyFails() {
        assertFalse(Moto2Coordinates.copy(Integer.MIN_VALUE, 0, text -> fail()));
        assertFalse(Moto2Coordinates.copy(90000001, 0, text -> fail()));
        assertFalse(Moto2Coordinates.copy(0, -180000001, text -> fail()));
        assertFalse(Moto2Coordinates.copy(0, 180000001, text -> fail()));
        assertFalse(Moto2Coordinates.copy(1, 2, text -> { throw new SecurityException(); }));
    }
}
