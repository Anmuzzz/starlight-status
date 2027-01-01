package dev.pulse;

import static dev.pulse.Monitor.*;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.*;
import android.os.*;
import android.view.*;
import android.widget.*;
import com.jcraft.jsch.*;
import java.io.*;
import java.text.SimpleDateFormat;
import java.util.*;
import org.json.*;

public class Main extends Activity implements SharedPreferences.OnSharedPreferenceChangeListener {
  int bg = 0xff17131f,
      panel = 0xff211b2a,
      accent = 0xffdfbaff,
      white = 0xfff1e8f7,
      muted = 0xffcbbbd5;
  LinearLayout root;
  ScrollView scroll;
  String id = "", dir = ".", remote;
  int page = 0, sequence = 0;
  Handler handler = new Handler();
  long next;
  Runnable tick =
      new Runnable() {
        public void run() {
          if (System.currentTimeMillis() >= next) refresh();
          handler.postDelayed(this, 5000);
        }
      };

  void refresh() {
    next = System.currentTimeMillis() + 60000;
    Context c = getApplicationContext();
    for (String k : db(this).getAll().keySet()) pool.execute(() -> probe(c, k));
  }

  public void onCreate(Bundle b) {
    super.onCreate(b);
    getWindow().setFlags(8192, 8192);
    scroll = new ScrollView(this);
    scroll.setBackgroundColor(bg);
    root = column();
    scroll.addView(root);
    setContentView(scroll);
    if (Build.VERSION.SDK_INT >= 35)
      scroll.setOnApplyWindowInsetsListener(
          (v, i) -> {
            Insets a = i.getInsets(WindowInsets.Type.systemBars());
            v.setPadding(a.left, a.top, a.right, a.bottom);
            return i;
          });
    if (b != null) {
      id = b.getString("id", "");
      dir = b.getString("dir", ".");
      page = b.getInt("page");
      remote = b.getString("remote");
    }
    schedule(this);
    show();
    if (Build.VERSION.SDK_INT >= 33 && getSharedPreferences("ui", 0).getBoolean("first", true)) {
      getSharedPreferences("ui", 0).edit().putBoolean("first", false).apply();
      requestPermissions(new String[] {"android.permission.POST_NOTIFICATIONS"}, 4);
    }
  }

  protected void onSaveInstanceState(Bundle b) {
    super.onSaveInstanceState(b);
    b.putString("id", id);
    b.putString("dir", dir);
    b.putInt("page", page);
    b.putString("remote", remote);
  }

  protected void onStart() {
    super.onStart();
    db(this).registerOnSharedPreferenceChangeListener(this);
    handler.post(tick);
    if (page != 3) show();
  }

  protected void onStop() {
    handler.removeCallbacks(tick);
    db(this).unregisterOnSharedPreferenceChangeListener(this);
    super.onStop();
  }

  public void onSharedPreferenceChanged(SharedPreferences p, String k) {
    if (page == 0 || page == 1 && id.equals(k)) show();
  }

  int dp(int n) {
    return Math.round(n * getResources().getDisplayMetrics().density);
  }

  LinearLayout column() {
    LinearLayout l = new LinearLayout(this);
    l.setOrientation(1);
    l.setPadding(dp(15), dp(13), dp(15), dp(13));
    return l;
  }

  void round(View v, int c) {
    GradientDrawable d = new GradientDrawable();
    d.setColor(c);
    d.setCornerRadius(dp(16));
    v.setBackground(d);
  }

  LinearLayout card() {
    LinearLayout l = column();
    round(l, panel);
    LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
    p.topMargin = dp(12);
    root.addView(l, p);
    return l;
  }

  TextView t(LinearLayout l, String s, int size, int color) {
    TextView v = new TextView(this);
    v.setText(s);
    v.setTextSize(size);
    v.setTextColor(color);
    v.setPadding(0, dp(4), 0, dp(4));
    if (size >= 19) v.setTypeface(Typeface.DEFAULT_BOLD);
    l.addView(v);
    return v;
  }

  void btn(LinearLayout l, String s, Runnable r) {
    TextView v = t(l, s, 15, accent);
    v.setGravity(17);
    v.setMinHeight(dp(48));
    round(v, 0xff1d3746);
    v.setOnClickListener(x -> r.run());
    LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
    if (l.getOrientation() == 0) {
      p.width = 0;
      p.weight = 1;
      p.rightMargin = dp(4);
    }
    p.topMargin = dp(7);
    v.setLayoutParams(p);
  }

  LinearLayout row() {
    LinearLayout l = new LinearLayout(this);
    root.addView(l);
    return l;
  }

  void toast(String s) {
    Toast.makeText(this, s, 1).show();
  }

  void go(int n) {
    page = n;
    scroll.scrollTo(0, 0);
    show();
  }

  public void onBackPressed() {
    if (page == 0) super.onBackPressed();
    else go(page == 1 ? 0 : 1);
  }

  String time(long n) {
    return n == 0
        ? "—"
        : new SimpleDateFormat("dd.MM HH:mm:ss", Locale.getDefault()).format(new Date(n));
  }

  String up(long n) {
    return n / 86400 + " д " + n / 3600 % 24 + " ч " + n / 60 % 60 + " мин";
  }

  String size(long n) {
    return android.text.format.Formatter.formatFileSize(this, n);
  }

  int color(String s) {
    return s.equals("ok") ? accent : s.equals("down") ? 0xffff878d : 0xffffcd83;
  }

  String status(String s) {
    return s.equals("ok")
        ? "В сети"
        : s.equals("down") ? "Нет связи" : s.equals("error") ? "Ошибка" : "Ожидание";
  }

  void bar(LinearLayout l, String title, long n, long total) {
    if (total <= 0) return;
    int v = (int) (100 * n / total);
    t(l, title + "    " + v + " %", 15, white);
    ProgressBar p = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
    p.setProgress(v);
    p.setProgressTintList(android.content.res.ColorStateList.valueOf(v > 89 ? 0xffffad83 : accent));
    l.addView(p, -1, dp(12));
  }

  void show() {
    sequence++;
    root.removeAllViews();
    if (page == 0) {
      t(root, "П У Л Ь С    /    МОНИТОРИНГ", 13, accent);
      Map<String, ?> all = db(this).getAll();
      t(root, "Серверы  ·  " + all.size(), 29, white);
      LinearLayout actions = row();
      btn(actions, "＋ Добавить", () -> edit(null));
      btn(
          actions,
          "↻ Проверить",
          () -> {
            refresh();
            toast("Проверка запущена");
          });
      if (all.isEmpty()) {
        LinearLayout l = card();
        t(l, "Первое подключение", 21, white);
        t(
            l,
            "Добавьте Linux-сервер с доступом по SSH. Подготовьте логин, пароль и отпечаток ключа"
                + " сервера.",
            16,
            muted);
      }
      for (String k : new TreeSet<>(all.keySet())) {
        JSONObject h = read(this, k), m = h.optJSONObject("metrics");
        String s = h.optString("state");
        LinearLayout l = card();
        t(
            l,
            "●  " + status(s) + (h.optInt("ms", -1) >= 0 ? "    " + h.optInt("ms") + " мс" : ""),
            14,
            color(s));
        t(l, h.optString("name") + "   ›", 22, white);
        t(l, h.optString("host") + "  ·  " + time(h.optLong("time")), 14, muted);
        if (m != null && s.equals("ok")) {
          bar(l, "CPU", m.optInt("cpu"), 100);
          t(
              l,
              "RAM "
                  + (100 - 100 * m.optLong("free") / Math.max(1, m.optLong("ram")))
                  + " %     ↑ "
                  + up(m.optLong("up")),
              14,
              muted);
        }
        l.setOnClickListener(
            v -> {
              id = k;
              go(1);
            });
      }
      t(
          root,
          "Опрос каждую минуту на экране. В фоне — от 15 мин, по расписанию Android.",
          13,
          muted);
      return;
    }
    JSONObject h = read(this, id);
    String s = h.optString("state");
    btn(root, page == 1 ? "‹  Серверы" : "‹  Обзор", this::onBackPressed);
    t(root, h.optString("name"), 26, white);
    if (page == 3) {
      files();
      return;
    }
    JSONArray log = h.optJSONArray("log");
    if (log == null) log = new JSONArray();
    if (page == 2) {
      t(root, "Последние 150 проверок", 16, muted);
      for (int i = log.length() - 1; i >= Math.max(0, log.length() - 150); i--) {
        JSONObject a = log.optJSONObject(i);
        String st = a.optString("state");
        t(
            root,
            time(a.optLong("time"))
                + "   "
                + status(st)
                + "  "
                + (a.optInt("ms") >= 0 ? a.optInt("ms") + " мс" : "")
                + "\n"
                + a.optString("event")
                + " "
                + a.optString("error"),
            14,
            color(st));
      }
      return;
    }
    t(root, h.optString("user") + "@" + h.optString("host") + ":" + h.optInt("port"), 15, muted);
    t(root, "● " + status(s) + "    " + time(h.optLong("time")), 16, color(s));
    if (!h.optString("error").isEmpty()) t(root, h.optString("error"), 14, muted);
    LinearLayout a = row();
    btn(
        a,
        "Опрос",
        () -> {
          String k = id;
          pool.execute(() -> probe(getApplicationContext(), k));
          toast("Проверка запущена");
        });
    btn(a, "Журнал", () -> go(2));
    btn(
        a,
        "Файлы",
        () -> {
          dir = ".";
          go(3);
        });
    if (log.length() > 0) {
      LinearLayout l = card();
      int online = 0;
      for (int i = 0; i < log.length(); i++) if (log.optJSONObject(i).optInt("ms") >= 0) online++;
      t(
          l,
          String.format(
              Locale.US,
              "TCP  %.1f %%   ·   %d проверок",
              100.0 * online / log.length(),
              log.length()),
          17,
          white);
      t(l, "Доступность порта  /  последние 60", 13, muted);
      LinearLayout chart = new LinearLayout(this);
      l.addView(chart);
      for (int i = Math.max(0, log.length() - 60); i < log.length(); i++) {
        View v = new View(this);
        v.setBackgroundColor(color(log.optJSONObject(i).optString("state")));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, dp(22), 1);
        p.rightMargin = dp(1);
        chart.addView(v, p);
      }
      for (int i = log.length() - 1; i >= 0; i--) {
        JSONObject e = log.optJSONObject(i);
        if (!e.optString("event").isEmpty()) {
          t(l, time(e.optLong("time")) + "   " + e.optString("event"), 14, muted);
          break;
        }
      }
    }
    JSONObject m = h.optJSONObject("metrics");
    if (m != null) {
      LinearLayout l = card();
      t(l, "Метрики  ·  " + time(h.optLong("good")), 14, accent);
      t(l, "↑ " + up(m.optLong("up")), 21, white);
      bar(l, "CPU", m.optLong("cpu"), 100);
      for (String key : new String[] {"ram", "swap", "disk"}) {
        long total = m.optLong(key),
            n =
                key.equals("disk")
                    ? m.optLong("used")
                    : total - m.optLong(key.equals("ram") ? "free" : "sf");
        bar(
            l,
            (key.equals("disk") ? "Диск /" : key.toUpperCase())
                + "   "
                + size(n * 1024)
                + " / "
                + size(total * 1024),
            n,
            total);
      }
      t(
          l,
          "Load  1 / 5 / 15 мин     "
              + m.optString("load")
              + "\nСеть    ↓ "
              + size(m.optLong("rx"))
              + "    ↑ "
              + size(m.optLong("tx")),
          15,
          muted);
      l = card();
      t(l, m.optString("node"), 19, white);
      t(
          l,
          m.optString("os")
              + "\n"
              + m.optString("kernel")
              + "\n"
              + m.optString("model")
              + "\nЛогических CPU   "
              + m.optString("cores"),
          15,
          muted);
    }
    btn(
        root,
        "Переименовать",
        () ->
            ask(
                "Название",
                h.optString("name"),
                name -> {
                  synchronized (Monitor.class) {
                    JSONObject x = read(this, id);
                    try {
                      x.put("name", name).put("rev", UUID.randomUUID().toString());
                      db(this).edit().putString(id, x.toString()).apply();
                    } catch (Exception e) {
                      toast(e.toString());
                    }
                  }
                }));
    btn(root, "Изменить подключение", () -> edit(id));
    btn(
        root,
        "Удалить из приложения",
        () ->
            confirm(
                "Удалить подключение и журнал?",
                () -> {
                  synchronized (Monitor.class) {
                    db(this).edit().remove(id).apply();
                  }
                  go(0);
                }));
  }

  interface Answer {
    void run(String s);
  }

  void ask(String title, String initial, Answer action) {
    EditText e = new EditText(this);
    e.setText(initial);
    new AlertDialog.Builder(this)
        .setTitle(title)
        .setView(e)
        .setNegativeButton("Отмена", null)
        .setPositiveButton(
            "ОК",
            (d, i) -> {
              String n = e.getText().toString().trim();
              if (!n.isEmpty()) action.run(n);
            })
        .show();
  }

  void confirm(String msg, Runnable r) {
    new AlertDialog.Builder(this)
        .setMessage(msg)
        .setNegativeButton("Отмена", null)
        .setPositiveButton("Подтвердить", (d, i) -> r.run())
        .show();
  }

  EditText field(LinearLayout l, String label, String val, int type) {
    EditText e = new EditText(this);
    e.setHint(label);
    e.setInputType(type);
    e.setSingleLine();
    e.setText(val);
    l.addView(e);
    return e;
  }

  void edit(String key) {
    JSONObject old = key == null ? new JSONObject() : read(this, key);
    LinearLayout l = column();
    ScrollView v = new ScrollView(this);
    v.addView(l);
    EditText name = field(l, "Название", old.optString("name"), 1),
        host = field(l, "IP или домен", old.optString("host"), 1),
        port = field(l, "Порт", old.optString("port", "22"), 2),
        user = field(l, "Логин SSH", old.optString("user"), 1),
        pwd = field(l, "Пароль SSH", "", 129);
    AlertDialog d =
        new AlertDialog.Builder(this)
            .setTitle("Подключение SSH")
            .setView(v)
            .setNegativeButton("Отмена", null)
            .setPositiveButton("Проверить", null)
            .show();
    d.getButton(-1)
        .setOnClickListener(
            b -> {
              try {
                int p = Integer.parseInt(port.getText().toString());
                String address = host.getText().toString().trim(),
                    login = user.getText().toString().trim(),
                    title = name.getText().toString().trim();
                if (p < 1 || p > 65535 || address.isEmpty() || login.isEmpty() || pwd.length() == 0)
                  throw new IOException();
                JSONObject x =
                    new JSONObject()
                        .put("name", title.isEmpty() ? address : title)
                        .put("host", address)
                        .put("port", p)
                        .put("user", login)
                        .put("pwd", secret(pwd.getText().toString(), true))
                        .put("rev", UUID.randomUUID().toString());
                if (address.equals(old.optString("host")) && p == old.optInt("port"))
                  x.put("pin", old.optString("pin"));
                b.setEnabled(false);
                verify(x, key == null ? UUID.randomUUID().toString() : key, d, b);
              } catch (Exception e) {
                toast("Проверьте адрес, порт, логин и пароль");
              }
            });
  }

  void verify(JSONObject x, String k, AlertDialog d, View b) {
    pool.execute(
        () -> {
          try {
            connect(x).disconnect();
            runOnUiThread(
                () -> {
                  if (!d.isShowing()) return;
                  d.dismiss();
                  synchronized (Monitor.class) {
                    JSONObject prior = read(this, k);
                    if (prior.optString("host").equals(x.optString("host"))
                        && prior.optInt("port") == x.optInt("port")) {
                      try {
                        for (String field :
                            new String[] {"metrics", "good", "log", "time", "state", "ms", "error"})
                          x.put(field, prior.opt(field));
                      } catch (JSONException ignored) {
                      }
                    }
                    db(this).edit().putString(k, x.toString()).apply();
                  }
                  id = k;
                  go(1);
                  pool.execute(() -> probe(getApplicationContext(), k));
                });
          } catch (Pin e) {
            runOnUiThread(
                () -> {
                  b.setEnabled(true);
                  if (!d.isShowing()) return;
                  if (x.has("pin")) {
                    toast("Ключ изменился. Подключение отклонено");
                    return;
                  }
                  confirm(
                      "Сверьте отпечаток SSH с администратором перед отправкой пароля.\n\n"
                          + x.optString("host")
                          + "\n"
                          + e.getMessage(),
                      () -> {
                        try {
                          x.put("pin", e.getMessage());
                          b.setEnabled(false);
                          verify(x, k, d, b);
                        } catch (Exception ignored) {
                        }
                      });
                });
          } catch (Exception e) {
            runOnUiThread(
                () -> {
                  b.setEnabled(true);
                  toast(e.toString());
                });
          }
        });
  }

  interface Work {
    void run(ChannelSftp f) throws Exception;
  }

  void transfer(Work w, boolean reload) {
    int seq = sequence;
    JSONObject h = read(this, id);
    pool.execute(
        () -> {
          try {
            Session s = connect(h);
            try {
              ChannelSftp f = (ChannelSftp) s.openChannel("sftp");
              f.connect(10000);
              w.run(f);
            } finally {
              s.disconnect();
            }
            if (reload)
              runOnUiThread(
                  () -> {
                    toast("Готово");
                    if (seq == sequence) show();
                  });
          } catch (Exception e) {
            runOnUiThread(
                () -> {
                  if (seq == sequence) {
                    toast(e.toString());
                    t(root, "Ошибка SFTP  " + e, 14, muted);
                  }
                });
          }
        });
  }

  String path(String base, String n) {
    return (base.equals("/") ? "" : base) + "/" + n;
  }

  boolean valid(String n) {
    return !n.isEmpty()
        && !n.equals(".")
        && !n.equals("..")
        && !n.matches("(?s).*[/*?\\\\\\p{Cntrl}].*");
  }

  void files() {
    int seq = sequence;
    String folder = dir;
    TextView label = t(root, "Подключение SFTP…", 16, muted);
    btn(root, "Обновить", this::show);
    transfer(
        f -> {
          String base = f.realpath(folder);
          if (!valid(base.replace("/", "_"))) throw new IOException("Недопустимый путь");
          Vector<ChannelSftp.LsEntry> entries = f.ls(base);
          entries.sort(Comparator.comparing(e -> !e.getAttrs().isDir()));
          runOnUiThread(
              () -> {
                if (seq != sequence) return;
                dir = base;
                label.setText(base);
                if (!base.equals("/"))
                  btn(
                      root,
                      "↑  На уровень выше",
                      () -> {
                        dir = base.substring(0, Math.max(1, base.lastIndexOf('/')));
                        show();
                      });
                LinearLayout a = row();
                btn(
                    a,
                    "＋ Папка",
                    () ->
                        ask(
                            "Новая папка",
                            "",
                            n -> {
                              if (valid(n)) transfer(s -> s.mkdir(path(base, n)), true);
                              else toast("Недопустимое имя");
                            }));
                btn(
                    a,
                    "Загрузить",
                    () ->
                        ask(
                            "Имя нового файла на сервере",
                            "",
                            n -> {
                              if (!valid(n)) {
                                toast("Недопустимое имя");
                                return;
                              }
                              remote = path(base, n);
                              startActivityForResult(
                                  new Intent(Intent.ACTION_OPEN_DOCUMENT)
                                      .setType("*/*")
                                      .addCategory(Intent.CATEGORY_OPENABLE),
                                  10);
                            }));
                for (ChannelSftp.LsEntry e : entries) {
                  String name = e.getFilename();
                  if (name.equals(".") || name.equals("..")) continue;
                  String full = path(base, name);
                  SftpATTRS at = e.getAttrs();
                  boolean folderEntry = at.isDir();
                  LinearLayout l = card();
                  t(l, (folderEntry ? "▸  " : "") + name, 17, white);
                  t(
                      l,
                      at.getPermissionsString()
                          + "    "
                          + size(at.getSize())
                          + "    "
                          + time(at.getMTime() * 1000L),
                      13,
                      muted);
                  l.setOnClickListener(
                      v -> {
                        if (!valid(name) || at.isLink()) {
                          toast("Ссылки и специальные имена недоступны");
                          return;
                        }
                        new AlertDialog.Builder(this)
                            .setTitle(name)
                            .setItems(
                                new String[] {
                                  folderEntry ? "Открыть" : "Скачать", "Переименовать", "Удалить"
                                },
                                (d, i) -> {
                                  if (i == 0) {
                                    if (folderEntry) {
                                      dir = full;
                                      show();
                                    } else {
                                      remote = full;
                                      startActivityForResult(
                                          new Intent(Intent.ACTION_CREATE_DOCUMENT)
                                              .setType("application/octet-stream")
                                              .putExtra(Intent.EXTRA_TITLE, name)
                                              .addCategory(Intent.CATEGORY_OPENABLE),
                                          11);
                                    }
                                  }
                                  if (i == 1)
                                    ask(
                                        "Новое имя",
                                        name,
                                        n -> {
                                          if (valid(n))
                                            transfer(
                                                s -> {
                                                  String dest = path(base, n);
                                                  absent(s, dest);
                                                  s.rename(full, dest);
                                                },
                                                true);
                                          else toast("Недопустимое имя");
                                        });
                                  if (i == 2)
                                    confirm(
                                        "Удалить с сервера без возможности восстановления?\n"
                                            + full,
                                        () ->
                                            transfer(
                                                s -> {
                                                  if (folderEntry) s.rmdir(full);
                                                  else s.rm(full);
                                                },
                                                true));
                                })
                            .show();
                      });
                }
              });
        },
        false);
  }

  void absent(ChannelSftp f, String p) throws Exception {
    try {
      f.lstat(p);
    } catch (SftpException e) {
      if (e.id == 2) return;
      throw e;
    }
    throw new IOException("Имя уже занято");
  }

  protected void onActivityResult(int request, int result, Intent data) {
    super.onActivityResult(request, result, data);
    if (result != RESULT_OK || data == null || remote == null) return;
    String p = remote;
    if (request == 10)
      transfer(
          f -> {
            absent(f, p);
            try (InputStream in = getContentResolver().openInputStream(data.getData())) {
              f.put(in, p);
            }
          },
          true);
    if (request == 11)
      transfer(
          f -> {
            try (OutputStream out = getContentResolver().openOutputStream(data.getData())) {
              f.get(p, out);
            }
          },
          true);
  }
}
