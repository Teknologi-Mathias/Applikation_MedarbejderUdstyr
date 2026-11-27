package dk.instore.inbase.klargoering;

import android.app.admin.DevicePolicyManager;
import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.os.UserManager;
import android.util.Base64;

import org.json.JSONObject;
import org.json.JSONTokener;

import java.io.File;
import java.io.FileOutputStream;
import java.security.MessageDigest;
import java.util.HashSet;
import java.util.Set;

/**
 * Installér en app (fx FL-UPDATE) på denne ene telefon – migrering 029, styrings-app 8.5.
 *
 * IN-STORE MDM sætter en anmodning på telefonen (Handling → Installér FL-UPDATE…). Tjekket
 * (Sporing) får så {pakke, version_code, version, sha256}. Er appen allerede installeret i
 * samme eller en nyere version, installeres intet. Ellers hentes filen med telefonens nøgle
 * (inbase_mdm_phone_package), kontrolsum og pakkenavn tjekkes, og den installeres stille (Device
 * Owner) og spærres mod afinstallation – som ved klargøringen. Svaret ({pakke, ok, fejl,
 * version}) sendes straks, og IN-STORE MDM nulstiller anmodningen.
 *
 * Fejler hentningen (fx intet net), sendes intet svar – så prøves der igen ved næste tjek.
 * Telefonen melder også de installerede versioner af de apps, den har fået anmodninger om
 * (rapport "pakker"), så IN-STORE MDM kan vise dem.
 */
final class Pakker {
    private static final String KENDTE = "pakker_kendte";   // pakkenavne, der er bedt om

    private Pakker() {}

    /** Installeret versionCode (0 = ikke installeret). */
    static long installeret(Context ctx, String pakke) {
        try {
            PackageInfo info = ctx.getPackageManager().getPackageInfo(pakke, 0);
            return info.getLongVersionCode();
        } catch (PackageManager.NameNotFoundException ex) {
            return 0;
        }
    }

    /** Rapport til tjekket: {pakkenavn: installeret versionCode} for de kendte apps. */
    static JSONObject rapport(Context ctx) throws Exception {
        JSONObject r = new JSONObject();
        for (String pakke : Sporing.de(ctx).getStringSet(KENDTE, new HashSet<>())) {
            r.put(pakke, installeret(ctx, pakke));
        }
        return r;
    }

    /** Svaret til IN-STORE MDM – eller null, hvis der skal prøves igen ved næste tjek. */
    static JSONObject tjek(Context ctx, String url, String navn, String noegle, JSONObject p)
            throws Exception {
        if (p == null) return null;
        String pakke = p.optString("pakke");
        long version = p.optLong("version_code");
        if (pakke.isEmpty() || version <= 0) return null;
        Set<String> kendte = new HashSet<>(Sporing.de(ctx).getStringSet(KENDTE, new HashSet<>()));
        if (kendte.add(pakke)) Sporing.de(ctx).edit().putStringSet(KENDTE, kendte).apply();

        JSONObject svar = new JSONObject().put("pakke", pakke);
        if (ctx.getPackageName().equals(pakke)) {
            return svar.put("ok", false).put("fejl", "Styrings-appen installeres ikke på denne måde.");
        }
        long har = installeret(ctx, pakke);
        if (har >= version) {
            return svar.put("ok", true).put("version", versionsnavn(ctx, pakke))
                    .put("fejl", "Allerede installeret (versionCode " + har + ") – intet ændret.");
        }
        // Installation kræver, at telefonen har været låst op siden opstart.
        if (!ctx.getSystemService(UserManager.class).isUserUnlocked()) return null;

        Object fil64 = new JSONTokener(Sporing.rpc(ctx, url, "inbase_mdm_phone_package",
                new JSONObject().put("p_name", navn).put("p_key", noegle).put("p_package", pakke)))
                .nextValue();
        if (!(fil64 instanceof String)) return null;      // anmodningen er annulleret imens
        byte[] apk = Base64.decode((String) fil64, Base64.DEFAULT);
        if (!hex(MessageDigest.getInstance("SHA-256").digest(apk)).equals(p.optString("sha256"))) {
            return svar.put("ok", false).put("fejl", "Kontrolsummen passer ikke.");
        }
        File fil = new File(ctx.getCacheDir(), "inbase-pakke.apk");
        try {
            try (FileOutputStream ud = new FileOutputStream(fil)) {
                ud.write(apk);
            }
            // Kun den app, der er bedt om, må installeres.
            PackageInfo indhold = ctx.getPackageManager().getPackageArchiveInfo(fil.getPath(), 0);
            if (indhold == null || !pakke.equals(indhold.packageName)) {
                return svar.put("ok", false).put("fejl", "Filen er ikke " + pakke + ".");
            }
            try {
                Installer.installer(ctx, fil);
            } catch (Exception ex) {
                return svar.put("ok", false).put("fejl", String.valueOf(ex.getMessage()));
            }
            // Som ved klargøringen: brugeren kan ikke afinstallere appen.
            ctx.getSystemService(DevicePolicyManager.class)
                    .setUninstallBlocked(AdminReceiver.komponent(ctx), pakke, true);
            return svar.put("ok", true).put("version", versionsnavn(ctx, pakke));
        } finally {
            fil.delete();
        }
    }

    private static String versionsnavn(Context ctx, String pakke) {
        try {
            return String.valueOf(ctx.getPackageManager().getPackageInfo(pakke, 0).versionName);
        } catch (PackageManager.NameNotFoundException ex) {
            return "";
        }
    }

    private static String hex(byte[] data) {
        StringBuilder tekst = new StringBuilder();
        for (byte b : data) tekst.append(String.format("%02x", b));
        return tekst.toString();
    }
}
