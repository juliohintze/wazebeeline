import java.util.Locale;

final class Moto2Language {
    static String current() {
        try {
            Class<?> settingsClass = Class.forName("com.waze.settings.SettingsNativeManager");
            Object settings = Class.forName("kotlinx.coroutines.db")
                    .getMethod("u", Class.class).invoke(null, settingsClass);
            if (settings != null) {
                // Waze's NativeManager.getLocale() reads the same display-language setting.
                String tag = (String) settingsClass.getMethod("getLanguagesLocaleNTV").invoke(settings);
                if (tag != null) {
                    return Locale.forLanguageTag(tag.trim().replace('_', '-')).getLanguage();
                }
            }
        } catch (ReflectiveOperationException | LinkageError ignored) {
            // The Waze settings service may be unavailable during startup.
        }
        return "";
    }

    private Moto2Language() {}
}
