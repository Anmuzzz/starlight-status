package dev.pulse;

import android.app.*;
import android.app.job.*;
import android.content.*;
import android.security.keystore.*;
import android.util.Base64;
import com.jcraft.jsch.*;
import java.io.*;
import java.net.*;
import java.security.*;
import java.util.*;
import java.util.concurrent.*;
import javax.crypto.*;
import javax.crypto.Cipher;
import javax.crypto.spec.*;
import org.json.*;

public class Monitor extends JobService {
  static final ExecutorService pool = Executors.newFixedThreadPool(5);
  static final Set<String> busy = ConcurrentHashMap.newKeySet();

  static SharedPreferences db(Context c) {
    return c.getSharedPreferences("hosts", 0);
  }

  static JSONObject read(Context c, String id) {
    try {
      return new JSONObject(db(c).getString(id, "{}"));
    } catch (Exception e) {
      return new JSONObject();
    }
  }

  static synchronized String secret(String input, boolean seal) throws Exception {
    KeyStore store = KeyStore.getInstance("AndroidKeyStore");
    store.load(null);
    if (!store.containsAlias("pulse")) {
      KeyGenerator g = KeyGenerator.getInstance("AES", "AndroidKeyStore");
      g.init(
          new KeyGenParameterSpec.Builder("pulse", 3)
              .setBlockModes("GCM")
              .setEncryptionPaddings("NoPadding")
              .build());
      g.generateKey();
    }
    Key key = store.getKey("pulse", null);
    Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
    if (seal) {
      cipher.init(1, key);
      return Base64.encodeToString(cipher.getIV(), 2)
          + "."
          + Base64.encodeToString(cipher.doFinal(input.getBytes("UTF-8")), 2);
    }
    String[] a = input.split("\\.");
    cipher.init(2, key, new GCMParameterSpec(128, Base64.decode(a[0], 2)));
    return new String(cipher.doFinal(Base64.decode(a[1], 2)), "UTF-8");
  }

  static class Pin extends Exception {
    Pin(String s) {
      super(s);
    }
  }

  static Session connect(JSONObject h) throws Exception {
    JSch j = new JSch();
    String[] seen = {""};
    j.setHostKeyRepository(
        new HostKeyRepository() {
          public int check(String host, byte[] key) {
            try {
              seen[0] =
                  "SHA256:"
                      + Base64.encodeToString(MessageDigest.getInstance("SHA-256").digest(key), 3);
            } catch (Exception e) {
              return CHANGED;
            }
            return seen[0].equals(h.optString("pin")) ? OK : CHANGED;
          }

          public HostKey[] getHostKey() {
            return new HostKey[0];
          }

          public HostKey[] getHostKey(String a, String b) {
            return getHostKey();
          }

          public String getKnownHostsRepositoryID() {
            return "Starlight Status";
          }

          public void add(HostKey k, UserInfo u) {}

          public void remove(String a, String b) {}

          public void remove(String a, String b, byte[] k) {}
        });
    Session s = j.getSession(h.getString("user"), h.getString("host"), h.getInt("port"));
    s.setConfig("StrictHostKeyChecking", "yes");
    s.setConfig("PreferredAuthentications", "password");
    s.setPassword(secret(h.getString("pwd"), false));
    s.setTimeout(12000);
    try {
      s.connect(10000);
      return s;
    } catch (Exception e) {
      s.disconnect();
      if (!seen[0].isEmpty() && !seen[0].equals(h.optString("pin"))) throw new Pin(seen[0]);
      throw e;
    }
  }

  static final String script =
      "export LC_ALL=C; cpu(){ awk '/^cpu /{printf \"%.0f"
          + " %.0f\",$2+$3+$4+$5+$6+$7+$8+$9,$5+$6;exit}' /proc/stat; }; set -- $(cpu); t=$1; i=$2;"
          + " echo boot=$(cat /proc/sys/kernel/random/boot_id); echo up=$(cut -d. -f1"
          + " /proc/uptime); echo os=$( ( . /etc/os-release; echo \"$PRETTY_NAME\" ) ); echo"
          + " kernel=$(uname -rm); echo node=$(hostname); echo model=$(awk -F': ' '/model"
          + " name|Hardware/{print $2;exit}' /proc/cpuinfo); echo cores=$(getconf"
          + " _NPROCESSORS_ONLN); echo load=$(cut -d' ' -f1-3 /proc/loadavg); awk"
          + " '/^MemTotal:/{print \"ram=\" $2}/^MemAvailable:/{print \"free=\""
          + " $2}/^SwapTotal:/{print \"swap=\" $2}/^SwapFree:/{print \"sf=\" $2}' /proc/meminfo; df"
          + " -Pk / | awk 'NR==2{print \"disk=\" $2;print \"used=\" $3}'; awk"
          + " 'NR>2&&$1!=\"lo:\"{r+=$2;s+=$10}END{printf \"rx=%.0f\\n"
          + "tx=%.0f\\n"
          + "\",r,s}' /proc/net/dev; sleep 1; set -- $(cpu); echo cpu=$((100-100*($2-i)/($1-t)))";

  static JSONObject stats(Session s) throws Exception {
    ChannelExec ch = (ChannelExec) s.openChannel("exec");
    ch.setCommand(script);
    InputStream in = ch.getInputStream();
    ch.connect(8000);
    long end = System.currentTimeMillis() + 15000;
    ByteArrayOutputStream out = new ByteArrayOutputStream();
    while (true) {
      if (System.currentTimeMillis() > end || out.size() > 65536)
        throw new IOException("Лимит сбора метрик");
      if (in.available() > 0) {
        out.write(in.read());
        continue;
      }
      if (ch.isClosed()) break;
      Thread.sleep(40);
    }
    JSONObject m = new JSONObject();
    for (String l : out.toString("UTF-8").split("\n")) {
      int p = l.indexOf('=');
      if (p > 0) m.put(l.substring(0, p), l.substring(p + 1).trim());
    }
    if (m.optLong("up", -1) < 0
        || m.optInt("cpu", -1) < 0
        || m.optLong("ram") == 0
        || m.optLong("disk") == 0) throw new IOException("Нет метрик Linux");
    return m;
  }

  static void probe(Context c, String id) {
    if (!busy.add(id)) return;
    try {
      JSONObject h = read(c, id);
      if (!h.has("host")) return;
      String state = "down", error = "", event = "";
      int ms = -1;
      long now = System.currentTimeMillis();
      JSONObject m = null, old = h.optJSONObject("metrics");
      try (Socket sock = new Socket()) {
        long start = System.nanoTime();
        sock.connect(new InetSocketAddress(h.getString("host"), h.getInt("port")), 5000);
        ms = (int) ((System.nanoTime() - start) / 1000000);
        state = "error";
      } catch (Exception e) {
        error = e.toString();
      }
      if (ms >= 0)
        try {
          Session s = connect(h);
          try {
            m = stats(s);
            state = "ok";
          } finally {
            s.disconnect();
          }
        } catch (Exception e) {
          error = e instanceof Pin ? "Ключ SSH изменился" : e.toString();
        }
      String prev = h.optString("state");
      if (!prev.equals(state))
        event =
            state.equals("ok")
                ? (prev.isEmpty() ? "Первый опрос" : "Восстановление")
                : state.equals("down") ? "Порт недоступен" : "Ошибка SSH или метрик";
      if (m != null) {
        if (old != null
            && (!m.optString("boot").isEmpty()
                    && !old.optString("boot").isEmpty()
                    && !m.optString("boot").equals(old.optString("boot"))
                || m.optLong("up") < old.optLong("up"))) event += " Рестарт";
        h.put("metrics", m).put("good", now);
      }
      JSONArray log = h.optJSONArray("log");
      if (log == null) log = new JSONArray();
      log.put(
          new JSONObject()
              .put("time", now)
              .put("ms", ms)
              .put("state", state)
              .put("event", event.trim())
              .put("error", error.substring(0, Math.min(240, error.length())))
              .put("cpu", m == null ? -1 : m.optInt("cpu")));
      while (log.length() > 1440) log.remove(0);
      h.put("log", log).put("time", now).put("state", state).put("ms", ms).put("error", error);
      synchronized (Monitor.class) {
        if (!read(c, id).optString("rev").equals(h.getString("rev"))) return;
        db(c).edit().putString(id, h.toString()).apply();
      }
      if (!event.isEmpty() && (!prev.isEmpty() || !state.equals("ok"))) {
        NotificationManager n = c.getSystemService(NotificationManager.class);
        n.createNotificationChannel(new NotificationChannel("events", "События серверов", 4));
        n.notify(
            id,
            1,
            new Notification.Builder(c, "events")
                .setSmallIcon(dev.pulse.R.drawable.pulse)
                .setContentTitle(h.optString("name"))
                .setContentText(event.trim())
                .setAutoCancel(true)
                .setContentIntent(
                    PendingIntent.getActivity(
                        c, 0, new Intent(c, Main.class), PendingIntent.FLAG_IMMUTABLE))
                .build());
      }
    } catch (Exception e) {
      android.util.Log.w("Pulse", "Проверка не завершена", e);
    } finally {
      busy.remove(id);
    }
  }

  static void schedule(Context c) {
    JobScheduler j = c.getSystemService(JobScheduler.class);
    if (j.getPendingJob(7) == null)
      j.schedule(
          new JobInfo.Builder(7, new ComponentName(c, Monitor.class))
              .setRequiredNetworkType(1)
              .setPeriodic(900000)
              .setPersisted(true)
              .build());
  }

  Future<?> job;

  public boolean onStartJob(JobParameters p) {
    job =
        pool.submit(
            () -> {
              for (String id : db(this).getAll().keySet()) {
                if (Thread.currentThread().isInterrupted()) return;
                probe(this, id);
              }
              jobFinished(p, false);
            });
    return true;
  }

  public boolean onStopJob(JobParameters p) {
    if (job != null) job.cancel(true);
    return true;
  }
}
