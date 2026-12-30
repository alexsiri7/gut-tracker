package net.interstellarai.guttracker;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import android.content.ComponentName;
import android.content.Context;
import android.content.pm.PackageManager;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;

/** The app opens full screen only if it and the web app name each other. */
@RunWith(RobolectricTestRunner.class)
public class AssetLinkTest {

    private static final String RELATION = "delegate_permission/common.handle_all_urls";

    @Test
    public void theAppAndTheWebAppNameEachOther() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        PackageManager packages = context.getPackageManager();

        // Gradle runs the tests in android/app.
        JSONObject web = new JSONArray(new String(
            Files.readAllBytes(Paths.get("../../web/frontend/public/.well-known/assetlinks.json")),
            StandardCharsets.UTF_8
        )).getJSONObject(0);
        JSONObject app = new JSONArray(context.getString(R.string.asset_statements)).getJSONObject(0);

        JSONObject target = web.getJSONObject("target");
        assertEquals("android_app", target.getString("namespace"));
        assertEquals(context.getPackageName(), target.getString("package_name"));
        assertHasRelation(web);
        assertHasRelation(app);

        JSONArray fingerprints = target.getJSONArray("sha256_cert_fingerprints");
        assertTrue(fingerprints.length() > 0);
        for (int i = 0; i < fingerprints.length(); i++) {
            String fingerprint = fingerprints.getString(i);
            assertTrue(fingerprint, fingerprint.matches("([0-9A-F]{2}:){31}[0-9A-F]{2}"));
        }

        String site = app.getJSONObject("target").getString("site");
        ComponentName main = new ComponentName(context, MainActivity.class);
        assertEquals(site + "/", packages.getActivityInfo(main, PackageManager.GET_META_DATA)
            .metaData.getString("android.support.customtabs.trusted.DEFAULT_URL"));
        String manifest = packages.getApplicationInfo(context.getPackageName(), PackageManager.GET_META_DATA)
            .metaData.getString("web_manifest_url");
        assertTrue(manifest, manifest.startsWith(site + "/"));
    }

    private static void assertHasRelation(JSONObject statement) throws JSONException {
        JSONArray relations = statement.getJSONArray("relation");
        for (int i = 0; i < relations.length(); i++) {
            if (RELATION.equals(relations.getString(i))) return;
        }
        throw new AssertionError("no " + RELATION + " in " + statement);
    }
}
