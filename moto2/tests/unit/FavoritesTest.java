import java.util.List;
import org.junit.Test;
import static org.junit.Assert.*;

public class FavoritesTest {
    private final Moto2Destinations.Sync sync = new Moto2Destinations.Sync();
    private final Moto2StopSearch.Stop first = saved("Praça");
    private final Moto2StopSearch.Stop second = saved("Outro favorito");

    private static Moto2StopSearch.Stop saved(String name) {
        return new Moto2StopSearch.Stop(new Object(), name, null, Moto2Strings.Text.SAVED_PLACE);
    }

    private Moto2StopSearch.Stop select(int index) {
        return Moto2StopSearch.savedPlace(sync.available(), index);
    }

    @Test public void DST01_firmwareBoundary() {
        assertFalse(Moto2Destinations.supportsSync(3, 99));
        assertFalse(Moto2Destinations.supportsSync(4, 2));
        assertTrue(Moto2Destinations.supportsSync(4, 3));
        assertTrue(Moto2Destinations.supportsSync(5, 0));
    }

    @Test public void DST01_publishOnlyWhenLastPacketAccepted() {
        var original = List.of(first);
        sync.update(original).forEach(sync::accepted);
        var reordered = List.of(second, first);
        var packets = sync.update(reordered);
        assertTrue(packets.size() > 1);
        packets.subList(0, packets.size() - 1).forEach(sync::accepted);
        assertSame(first, select(0));
        assertTrue(sync.update(List.of()).isEmpty());
        byte[] last = packets.get(packets.size() - 1);
        sync.accepted(last.clone());
        assertSame(first, select(0));
        sync.accepted(last);
        assertSame(second, select(0));
        assertSame(first, select(1));
        assertTrue(sync.update(reordered).isEmpty());
    }

    @Test public void DST01_failedRefreshPreservesListAndEmptyResponseClearsIt() {
        sync.update(List.of(first)).forEach(sync::accepted);
        assertTrue(sync.update(null).isEmpty());
        assertSame(first, select(0));
        var clear = sync.update(List.of());
        assertArrayEquals(new byte[]{0x2b, 0x50}, clear.get(0));
        assertSame(first, select(0));
        clear.forEach(sync::accepted);
        assertNull(select(0));
        assertTrue(sync.update(List.of()).isEmpty());
    }

    @Test public void DST02_duplicateLabelsSelectByIndexAndRejectInvalidIndex() {
        var duplicate = saved("Praça");
        sync.update(List.of(first, duplicate)).forEach(sync::accepted);
        assertSame(first, select(0));
        assertSame(duplicate, select(1));
        assertNull(select(-1));
        assertNull(select(2));
        assertNull(select(65535));
        assertNull(Moto2StopSearch.savedPlace(null, 0));
    }

    @Test public void DST02_sameDisplayNameRefreshesAddressWithoutWritingAgain() {
        sync.update(List.of(first)).forEach(sync::accepted);
        var moved = saved("Praca");
        assertTrue(sync.update(List.of(moved)).isEmpty());
        assertNotSame(first.place(), select(0).place());
        assertSame(moved, select(0));
    }

    @Test public void DST01_newSessionResendsEvenUnchangedFavorites() {
        var places = List.of(first);
        sync.update(places).forEach(sync::accepted);
        var next = new Moto2Destinations.Sync();
        assertTrue(next.available().isEmpty());
        assertFalse(next.update(places).isEmpty());
    }
}
