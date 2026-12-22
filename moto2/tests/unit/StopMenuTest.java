import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.PriorityQueue;
import java.util.function.Consumer;
import org.junit.Test;
import static org.junit.Assert.*;

public class StopMenuTest {
    private static final Moto2StopSearch.Stop HOME = saved("Casa");
    private static final Moto2StopSearch.Stop WORK = saved("Escritório");

    private static Moto2StopSearch.Stop saved(String name) {
        return new Moto2StopSearch.Stop(new Object(), name, null, Moto2Strings.Text.SAVED_PLACE);
    }

    private record Task(long at, Runnable action) {}

    /** A deterministic UI clock. Waze replies are explicitly delivered by each test. */
    private static final class Menu extends Moto2StopMenu {
        final PriorityQueue<Task> jobs = new PriorityQueue<>(Comparator.comparingLong(Task::at));
        final List<Boolean> leds = new ArrayList<>();
        final List<Moto2StopSearch.Stop> additions = new ArrayList<>();
        int checks, removals, searches;
        boolean connected = true;
        boolean allowed = true;
        long clock;
        String text, category;
        Consumer<List<Moto2StopSearch.Stop>> results;
        Consumer<Boolean> waypoint, added;

        @Override boolean active() { return connected; }
        @Override long now() { return clock; }
        @Override void post(Runnable action) { action.run(); }
        @Override void delay(Runnable action, long ms) { jobs.add(new Task(clock + ms, action)); }
        @Override void cancel(Runnable action) { jobs.removeIf(job -> job.action() == action); }
        final Moto2TextScroll scroll = new Moto2TextScroll(new android.os.Handler(null) {
            @Override public boolean postDelayed(Runnable action, long ms) {
                Menu.this.delay(action, ms);
                return true;
            }
            @Override public void removeCallbacks(Runnable action) { cancel(action); }
        }, value -> text = value);
        @Override void display(String value) { scroll.stop(); scroll.show(value); }
        @Override void clearText() { scroll.stop(); text = null; }
        @Override void pulseLed(boolean green) { leds.add(green); }
        @Override void searchNearby(String id, Consumer<List<Moto2StopSearch.Stop>> complete) {
            searches++;
            category = id;
            results = complete;
        }
        @Override void loadSavedPlaces(Consumer<List<Moto2StopSearch.Stop>> complete) {
            searchNearby("favorites", complete);
        }
        @Override void checkWaypoint(Consumer<Boolean> complete) {
            checks++;
            waypoint = complete;
        }
        @Override boolean canAddWaypoint() { return allowed; }
        @Override void removeWaypoint() { removals++; }
        @Override void addWaypoint(Moto2StopSearch.Stop stop, Consumer<Boolean> complete) {
            additions.add(stop);
            added = complete;
        }

        void advance(long ms) {
            long end = clock + ms;
            while (!jobs.isEmpty() && jobs.peek().at() <= end) {
                Task next = jobs.remove();
                clock = next.at();
                android.os.SystemClock.now = 10000 + clock;
                next.action().run();
            }
            clock = end;
            android.os.SystemClock.now = 10000 + clock;
        }
    }

    private final Menu menu = new Menu();

    @org.junit.After public void resetClock() { android.os.SystemClock.now = 10000; }

    private void openSaved() {
        menu.confirm();
        menu.move(-1);
        menu.confirm();
        assertEquals("favorites", menu.category);
        menu.results.accept(List.of(HOME, WORK));
    }

    private void replace() {
        openSaved();
        menu.confirm();
        menu.waypoint.accept(true);
        assertEquals("Replace stop?", menu.text);
        assertEquals(0, menu.removals);
        menu.move(1);
        menu.confirm();
        assertEquals(1, menu.removals);
    }

    @Test public void DST03_inactiveAndBusyIgnoreConfirmation() {
        menu.connected = false;
        menu.confirm();
        assertFalse(menu.visible());
        menu.connected = true;
        menu.confirm();
        menu.confirm();
        menu.confirm();
        menu.move(1);
        assertEquals("Searching...", menu.text);
        assertEquals("GAS_STATION", menu.category);
        assertEquals(1, menu.searches);
    }

    @Test public void DST03_categoriesWrapAndResetIdleTimeout() {
        menu.confirm();
        assertEquals("Fuel stations", menu.text);
        menu.move(-1);
        assertEquals("Saved places", menu.text);
        menu.move(1);
        assertEquals("Fuel stations", menu.text);
        menu.advance(9999);
        menu.move(1);
        menu.advance(9999);
        assertEquals("Parking", menu.text);
        menu.advance(1);
        assertNull(menu.text);
        assertFalse(menu.selecting());
        assertFalse(menu.visible());
    }

    @Test public void DST03_savedResultsWrapInBothDirections() {
        openSaved();
        assertEquals("Casa", menu.text);
        menu.move(-1);
        assertEquals("Escritorio", menu.text);
        menu.move(1);
        assertEquals("Casa", menu.text);
        menu.advance(10000);
        assertNull(menu.text);
    }

    @Test public void DST04_nearbyKeepsFullNamesAndSavedLabelsFitTheDisplay() {
        var longName = new Moto2StopSearch.Stop(null, "Árvore da cidade", 12L, Moto2Strings.Text.FUEL_STOP);
        var noGps = new Moto2StopSearch.Stop(null, "<> ", -1L, Moto2Strings.Text.PARKING_STOP);
        assertEquals("9 12km Arvore da cidade", longName.label(9));
        assertEquals("10 ?km Fuel station",
                new Moto2StopSearch.Stop(null, "<>", -1L, Moto2Strings.Text.FUEL_STOP).label(10));
        assertEquals("1 ?km Parking", noGps.label(1));
        assertEquals("Saved place", saved(null).label(1));
        assertEquals("123456789012345", saved("1234567890123456").label(1));
    }

    @Test public void DST04_tenthStationWrapsAndCanBeSelected() throws ReflectiveOperationException {
        var results = Moto2StopSearch.nearbyResults(List.of(0,1,2,3,4,5,6,7,8,9,10),
                i -> (int) i == 0 ? null : new Moto2StopSearch.Stop(i, "Fuel", 3L, Moto2Strings.Text.FUEL_STOP));
        assertEquals(10, results.size());
        menu.confirm();
        menu.confirm();
        menu.results.accept(results);
        menu.move(-1);
        assertEquals("10 3km Fuel", menu.text);
        menu.move(1);
        assertEquals("1 3km Fuel", menu.text);
        menu.move(-1);
        menu.confirm();
        menu.waypoint.accept(false);
        assertEquals(10, menu.additions.get(0).place());
    }

    @Test public void DST04_longResultScrollsUntilTheLastWindowThenCloses() {
        menu.confirm();
        menu.confirm();
        menu.results.accept(List.of(
                new Moto2StopSearch.Stop(null, "ABCDEFGHIJKLMNOPQRSTUVWX", 2L, Moto2Strings.Text.FUEL_STOP),
                new Moto2StopSearch.Stop(null, "123456789", 1L, Moto2Strings.Text.FUEL_STOP)));
        menu.advance(1999);
        assertEquals("1 2km ABCDEFGHI", menu.text);
        menu.advance(1);
        assertEquals(" 2km ABCDEFGHIJ", menu.text);
        menu.move(1);
        menu.advance(3000);
        assertEquals("2 1km 123456789", menu.text);
        menu.move(-1);
        assertEquals("1 2km ABCDEFGHI", menu.text);
        menu.advance(9000);
        assertEquals("JKLMNOPQRSTUVWX", menu.text);
        menu.advance(2000);
        assertNull(menu.text);
        assertTrue(menu.jobs.isEmpty());
    }

    @Test public void DST04_confirmCancelsScrolling() {
        menu.confirm();
        menu.confirm();
        menu.results.accept(List.of(new Moto2StopSearch.Stop(null, "Central Station", 2L,
                Moto2Strings.Text.FUEL_STOP)));
        menu.confirm();
        menu.advance(3000);
        assertEquals("Calculating...", menu.text);
    }

    @Test public void DST04_skipInvalidParkingVenuesAndSelectTenth() throws ReflectiveOperationException {
        var venues = List.of(0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10);
        var results = Moto2StopSearch.nearbyResults(venues, item -> {
            int index = (int) item;
            if (index == 0) return null;
            return new Moto2StopSearch.Stop(item, "Lot", (long) index, Moto2Strings.Text.PARKING_STOP);
        });
        assertEquals(10, results.size());
        assertEquals("1 1km Lot", results.get(0).label(1));
        menu.confirm();
        menu.move(1);
        menu.confirm();
        assertEquals("PARKING_LOT", menu.category);
        menu.results.accept(results);
        menu.move(-1);
        assertEquals("10 10km Lot", menu.text);
        menu.confirm();
        menu.waypoint.accept(false);
        assertEquals(10, menu.additions.get(0).place());
    }

    @Test public void DST04_failureEmptyAndExpiredSearch() {
        menu.confirm();
        menu.move(1);
        menu.confirm();
        assertEquals("PARKING_LOT", menu.category);
        menu.results.accept(null);
        assertEquals("Search failed", menu.text);
        menu.confirm();
        menu.confirm();
        menu.results.accept(List.of());
        assertEquals("No results", menu.text);
        menu.confirm();
        menu.confirm();
        var stale = menu.results;
        menu.advance(10000);
        openSaved();
        stale.accept(List.of(WORK));
        assertEquals("Casa", menu.text);
    }

    @Test public void DST05_addSelectedStopOnlyOnceAndCancelTimeout() {
        openSaved();
        menu.move(1);
        menu.confirm();
        menu.confirm();
        assertEquals(1, menu.checks);
        menu.waypoint.accept(false);
        assertEquals(List.of(WORK), menu.additions);
        menu.advance(59999);
        assertEquals("Calculating...", menu.text);
        menu.added.accept(true);
        menu.advance(1000);
        assertEquals(List.of(true), menu.leds);
        assertNull(menu.text);
    }

    @Test public void DST05_timeoutDiscardsLateSuccess() {
        openSaved();
        menu.confirm();
        menu.waypoint.accept(false);
        menu.advance(60000);
        menu.added.accept(true);
        assertEquals(List.of(false), menu.leds);
        assertEquals("Routing failed", menu.text);
        menu.advance(10000);
        assertFalse(menu.visible());
    }

    @Test public void DST05_failedLookupDoesNotChangeRoute() {
        openSaved();
        menu.confirm();
        menu.waypoint.accept(null);
        assertEquals(List.of(false), menu.leds);
        assertTrue(menu.additions.isEmpty());
        assertEquals(0, menu.removals);
    }

    @Test public void DST05_closeInvalidatesPendingCheck() {
        openSaved();
        menu.confirm();
        menu.connected = false;
        menu.close();
        menu.waypoint.accept(false);
        menu.advance(60000);
        assertTrue(menu.leds.isEmpty());
        assertTrue(menu.additions.isEmpty());
    }

    @Test public void DST06_noRemovalWithoutSecondConfirmation() {
        openSaved();
        menu.confirm();
        menu.waypoint.accept(true);
        menu.advance(10000);
        menu.confirm();
        assertEquals("Fuel stations", menu.text);
        assertEquals(0, menu.removals);
        assertTrue(menu.additions.isEmpty());
    }

    @Test public void DST06_waitForRemovalAndCoordinatorReadiness() {
        replace();
        menu.waypoint.accept(true);
        menu.advance(249);
        assertEquals(2, menu.checks);
        menu.advance(1);
        assertEquals(3, menu.checks);
        menu.allowed = false;
        menu.waypoint.accept(false);
        assertTrue(menu.additions.isEmpty());
        menu.advance(250);
        menu.allowed = true;
        menu.waypoint.accept(false);
        assertEquals(List.of(HOME), menu.additions);
        menu.added.accept(false);
        assertEquals(List.of(false), menu.leds);
        assertEquals("Routing failed", menu.text);
        assertEquals(1, menu.removals);
    }

    @Test public void DST06_lateRemovalDoesNotAddStop() {
        replace();
        menu.advance(10000);
        menu.waypoint.accept(false);
        assertEquals(List.of(false), menu.leds);
        assertTrue(menu.additions.isEmpty());
    }

    @Test public void DST06_missingReplyFallsBackToCalculationTimeout() {
        replace();
        menu.advance(59999);
        assertEquals("Calculating...", menu.text);
        menu.advance(1);
        assertEquals(List.of(false), menu.leds);
        menu.waypoint.accept(false);
        assertTrue(menu.additions.isEmpty());
    }

    @Test public void DST06_disconnectCancelsScheduledPoll() {
        replace();
        menu.waypoint.accept(true);
        menu.close();
        menu.advance(60000);
        assertEquals(2, menu.checks);
        assertTrue(menu.leds.isEmpty());
    }
}
