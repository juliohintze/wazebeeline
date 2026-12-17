import android.location.Location;
import android.util.Log;
import java.lang.reflect.Proxy;
import java.text.Normalizer;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.function.Consumer;

/** Adapter for the nearby search, saved places and waypoint coordinator in the test Waze build. */
final class Moto2StopSearch {
    private static final int MAX_NEARBY_RESULTS = 9;

    record Stop(Object place, String name, Long kilometers, Moto2Strings.Text fallback) {
        String label(int number) {
            String asciiName = Normalizer.normalize(name == null ? "" : name, Normalizer.Form.NFD)
                    .replaceAll("\\p{M}", "").replaceAll("[^ -~]|[<>]", " ").trim();
            if (kilometers == null) {
                return asciiName.isEmpty() ? fallback.get()
                        : asciiName.substring(0, Math.min(asciiName.length(), Moto2Strings.DISPLAY_LIMIT));
            }
            String prefix = number + " ";
            String suffix = " " + (kilometers < 0 ? "?km" : kilometers + "km");
            if (asciiName.isEmpty()) {
                asciiName = fallback.get();
            }
            int nameLimit = Moto2Strings.DISPLAY_LIMIT - prefix.length() - suffix.length();
            return prefix + asciiName.substring(0, Math.min(asciiName.length(), nameLimit)) + suffix;
        }
    }

    static void searchNearby(String categoryId, Location origin, Consumer<List<Stop>> complete) {
        try {
            Class<?> service = waze("search.be");
            Class<?> query = waze("ab.a.f.e");
            Object category = waze("az.c.d").getConstructor(String.class).newInstance(categoryId);
            Class<?> client = waze("cn.d");
            Class<?> continuation = Class.forName("g.d.e");
            Object suspended = Class.forName("g.d.a.a").getField("a").get(null);
            Object context = Class.forName("g.d.k").getField("a").get(null);
            Object callback = Proxy.newProxyInstance(continuation.getClassLoader(),
                    new Class<?>[]{continuation}, (proxy, method, arguments) -> {
                        if (method.getName().equals("getContext")) {
                            return context;
                        }
                        if (method.getName().equals("resumeWith")) {
                            deliver(arguments[0], categoryId, origin, complete);
                        }
                        return null;
                    });
            Object result = service.getMethod("g", query, Set.class, client, continuation)
                    .invoke(resolve(service), category, Set.of(), client.getField("MOBILE").get(null), callback);
            if (result != suspended) {
                deliver(result, categoryId, origin, complete);
            }
        } catch (ReflectiveOperationException | RuntimeException error) {
            Log.e("Moto2Ble", "Could not start nearby search", error);
            complete.accept(null);
        }
    }

    interface NearbyReader {
        Stop read(Object item) throws ReflectiveOperationException;
    }

    static List<Stop> nearbyResults(List<?> venues, NearbyReader reader) throws ReflectiveOperationException {
        List<Stop> stops = new ArrayList<>();
        for (Object item : venues) {
            Stop stop = reader.read(item);
            if (stop == null) continue;
            stops.add(stop);
            if (stops.size() == MAX_NEARBY_RESULTS) break;
        }
        return List.copyOf(stops);
    }

    private static void deliver(Object result, String categoryId, Location origin,
            Consumer<List<Stop>> complete) {
        try {
            Class.forName("d.a.h.ad").getMethod("d", Object.class).invoke(null, result);
            if (!waze("search.bd").isInstance(result)) {
                Log.w("Moto2Ble", "Nearby search returned " + (result == null ? "null" : result.getClass().getName()));
                complete.accept(null);
                return;
            }
            Object response = waze("search.bd").getMethod("a").invoke(result);
            List<?> venues = (List<?>) waze("az.c.l").getMethod("d").invoke(response);
            Class<?> venue = waze("az.d.n");
            Class<?> coordinate = waze("shared_infra.h.b");
            var name = venue.getMethod("C");
            var position = venue.getMethod("i");
            var latitude = coordinate.getMethod("a");
            var longitude = coordinate.getMethod("b");
            float[] distance = new float[1];
            complete.accept(nearbyResults(venues, item -> {
                Object point = position.invoke(item);
                if (point == null) {
                    return null;
                }
                long kilometers = -1;
                if (origin != null) {
                    Location.distanceBetween(origin.getLatitude(), origin.getLongitude(),
                            (double) latitude.invoke(point), (double) longitude.invoke(point), distance);
                    kilometers = Math.round(distance[0] / 1000.0);
                }
                String title = (String) name.invoke(item);
                Moto2Strings.Text fallback = categoryId.equals("gas_station")
                        ? Moto2Strings.Text.FUEL_STOP : Moto2Strings.Text.PARKING_STOP;
                return new Stop(item, title, kilometers, fallback);
            }));
        } catch (ReflectiveOperationException | RuntimeException error) {
            Log.e("Moto2Ble", "Could not read nearby search results", error);
            complete.accept(null);
        }
    }

    static void loadSavedPlaces(Consumer<List<Stop>> complete) {
        try {
            Class<?> service = waze("favorites.j");
            Class<?> function = Class.forName("g.h.a.l");
            Object unit = Class.forName("g.ab").getField("a").get(null);
            Object callback = Proxy.newProxyInstance(function.getClassLoader(),
                    new Class<?>[]{function}, (proxy, method, arguments) -> {
                        if (method.getName().equals("invoke")) {
                            deliverSavedPlaces(arguments[0], complete);
                        }
                        return unit;
                    });
            service.getMethod("a", function).invoke(resolve(service), callback);
        } catch (ReflectiveOperationException | RuntimeException error) {
            Log.e("Moto2Ble", "Could not load saved places", error);
            complete.accept(null);
        }
    }

    private static void deliverSavedPlaces(Object result, Consumer<List<Stop>> complete) {
        try {
            List<?> favorites = (List<?>) waze("jni.protos.favorites.Favorites")
                    .getMethod("getFavoritesList").invoke(result);
            Class<?> favorite = waze("z.b");
            var wrapper = favorite.getConstructor(waze("jni.protos.favorites.Favorite"));
            var address = favorite.getMethod("h");
            var title = favorite.getMethod("i");
            List<Stop> stops = new ArrayList<>();
            for (Object item : favorites) {
                Object savedPlace = wrapper.newInstance(item);
                stops.add(new Stop(address.invoke(savedPlace), (String) title.invoke(savedPlace),
                        null, Moto2Strings.Text.SAVED_PLACE));
            }
            complete.accept(List.copyOf(stops));
        } catch (ReflectiveOperationException | RuntimeException error) {
            Log.e("Moto2Ble", "Could not read saved places", error);
            complete.accept(null);
        }
    }

    static void checkWaypoint(Consumer<Boolean> complete) {
        try {
            Class<?> drive = waze("navigate.DriveToNativeManager");
            Class<?> function = Class.forName("g.h.a.l");
            Object unit = Class.forName("g.ab").getField("a").get(null);
            Object callback = Proxy.newProxyInstance(function.getClassLoader(),
                    new Class<?>[]{function}, (proxy, method, arguments) -> {
                        if (method.getName().equals("invoke")) {
                            complete.accept((Boolean) arguments[0]);
                        }
                        return unit;
                    });
            drive.getMethod("isNavigatingToWaypoint", function).invoke(resolve(drive), callback);
        } catch (ReflectiveOperationException | RuntimeException error) {
            Log.e("Moto2Ble", "Could not check current waypoint", error);
            complete.accept(null);
        }
    }

    static void addWaypoint(Stop stop, Consumer<Boolean> complete) {
        navigate(stop, true, complete);
    }

    static Stop savedPlace(List<Stop> places, int index) {
        return places != null && index >= 0 && index < places.size() ? places.get(index) : null;
    }

    static void startSavedPlaceRoute(List<Stop> places, int index) {
        if (places == null) {
            Log.w("Moto2Ble", "Could not load saved destination index " + index);
            return;
        }
        Stop place = savedPlace(places, index);
        if (place == null) {
            Log.w("Moto2Ble", "Saved destination index unavailable: " + index);
            return;
        }
        Log.i("Moto2Ble", "Requesting route to saved destination index " + index);
        navigate(place, false, started ->
                Log.i("Moto2Ble", "Saved destination route index " + index + " started=" + started));
    }

    private static void navigate(Stop stop, boolean waypoint, Consumer<Boolean> complete) {
        try {
            Object target = stop.place();
            Class<?> place = waze("place.data.AddressItem");
            if (stop.kilometers() != null) {
                target = waze("az.d.s").getMethod("i", waze("az.d.n")).invoke(null, target);
                place = waze("place.data.r");
            }
            Object destination = waze("modules.navigation.ae").getConstructor(place).newInstance(target);
            Class<?> request = waze("modules.navigation.ak");
            Class<?> source = waze("modules.navigation.ad");
            Class<?> waypointMode = waze("modules.navigation.ap");
            Class<?> routeSelection = waze("modules.navigation.ao");
            // Use the same request as search navigation or the Home shortcut.
            Object arguments = request.getConstructor(source, waze("modules.navigation.ag"),
                    waze("az.d.s"), boolean.class, waypointMode, routeSelection, boolean.class,
                    waze("modules.navigation.an"), java.util.UUID.class, int.class)
                    .newInstance(source.getField("z").get(null), destination, null, waypoint,
                            waypointMode.getField(waypoint ? "b" : "a").get(null),
                            routeSelection.getField("b").get(null),
                            false, null, null, waypoint ? 0x2c0 : 0x3cc);
            Class<?> coordinator = waze("modules.navigation.bn");
            Class<?> continuation = Class.forName("g.d.e");
            Object suspended = Class.forName("g.d.a.a").getField("a").get(null);
            Object context = Class.forName("g.d.k").getField("a").get(null);
            Object started = waze("modules.navigation.ah").getField("a").get(null);
            Object callback = Proxy.newProxyInstance(continuation.getClassLoader(),
                    new Class<?>[]{continuation}, (proxy, method, values) -> {
                        if (method.getName().equals("getContext")) {
                            return context;
                        }
                        if (method.getName().equals("resumeWith")) {
                            complete.accept(values[0] == started);
                        }
                        return null;
                    });
            Object operation = coordinator.getMethod("e", request)
                    .invoke(resolve(coordinator), arguments);
            Object deferred = waze("shared_infra.coordinators.c").getMethod("d").invoke(operation);
            // Await the coordinator's NAVIGATION_STARTED, ERROR or CANCELED result.
            Object result = Class.forName("kotlinx.coroutines.am").getMethod("c", continuation)
                    .invoke(deferred, callback);
            if (result != suspended) {
                complete.accept(result == started);
            }
        } catch (ReflectiveOperationException | RuntimeException error) {
            Log.e("Moto2Ble", "Could not start navigation request", error);
            complete.accept(false);
        }
    }

    static boolean canAddWaypoint() {
        try {
            // The coordinator uses this state to decide if a request can remain a waypoint.
            Class<?> navigation = waze("navigate.ej");
            return (boolean) navigation.getMethod("E").invoke(resolve(navigation));
        } catch (ReflectiveOperationException | RuntimeException error) {
            Log.e("Moto2Ble", "Could not check active route", error);
            return false;
        }
    }

    private static Object resolve(Class<?> service) throws ReflectiveOperationException {
        return Class.forName("kotlinx.coroutines.db").getMethod("u", Class.class).invoke(null, service);
    }

    private static Class<?> waze(String name) throws ClassNotFoundException {
        return Class.forName("com.waze." + name);
    }
}
