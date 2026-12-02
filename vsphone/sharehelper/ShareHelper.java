import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import java.lang.reflect.Method;
import java.util.ArrayList;

/** Kirim banyak foto sekaligus ke TikTok (ACTION_SEND_MULTIPLE) — `am start` tidak bisa mengirim daftar Uri.
 *  Jalankan sebagai root: CLASSPATH=orna_share.dex app_process /system/bin ShareHelper <pkg> <mime> <uri1,uri2,...> */
public class ShareHelper {
    public static void main(String[] a) throws Exception {
        String pkg = a[0], mime = a[1];
        ArrayList<Uri> uris = new ArrayList<>();
        for (String s : a[2].split(",")) uris.add(Uri.parse(s));
        Intent it = new Intent(Intent.ACTION_SEND_MULTIPLE);
        it.setType(mime);
        it.setPackage(pkg);
        it.putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris);
        ClipData cd = ClipData.newRawUri("", uris.get(0));
        for (int i = 1; i < uris.size(); i++) cd.addItem(new ClipData.Item(uris.get(i)));
        it.setClipData(cd);
        it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION);

        Class<?> sm = Class.forName("android.os.ServiceManager");
        Object binder = sm.getMethod("getService", String.class).invoke(null, "activity");
        Class<?> stub = Class.forName("android.app.IActivityManager$Stub");
        Object am = stub.getMethod("asInterface", android.os.IBinder.class).invoke(null, binder);
        for (Method m : am.getClass().getMethods()) {
            if (!m.getName().equals("startActivityAsUser")) continue;
            Class<?>[] p = m.getParameterTypes();
            // Android 10: (caller, callingPackage, intent, resolvedType, resultTo, resultWho, requestCode, flags, profiler, options, userId)
            // Android 11+: (caller, callingPackage, callingFeatureId, intent, resolvedType, resultTo, resultWho, requestCode, flags, profiler, options, userId)
            String[] strs = p.length >= 12 ? new String[]{"com.android.shell", null, mime, null} : new String[]{"com.android.shell", mime, null};
            Object[] v = new Object[p.length];
            int si = 0;
            for (int i = 0; i < p.length; i++) {
                if (p[i] == Intent.class) v[i] = it;
                else if (p[i] == String.class) v[i] = si < strs.length ? strs[si++] : null;
                else if (p[i] == int.class) v[i] = 0;
                else v[i] = null;
            }
            Object r = m.invoke(am, v);
            System.out.println("OK result=" + r + " params=" + p.length);
            return;
        }
        System.out.println("GAGAL: startActivityAsUser tidak ditemukan");
    }
}
