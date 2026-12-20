"""フェーズ9：366ページのHTMLを生成する。

使い方（Python は pyswisseph 入りの仮想環境で）:
  python work/scripts/build_html.py 0101 0229 0120     # 指定した日 → work/out/html/MMDD.html
  python work/scripts/build_html.py --all              # 366日すべて
  python work/scripts/build_html.py --sample 0101      # 確認用 → work/out/sample/MMDD.html（相対パスの共通CSS/JS）
  オプション: --text-dir DIR（文章JSONの置き場所。既定 work/text）／--updated 2026-10-10（最終更新日）

出力:
  work/out/assets/fh-b27.css            共通CSS（templates/fh-b27.css をそのまま）
  work/out/assets/fh-b27.js             共通JS（templates/fh-b27.js に知識ベースの表・2027年の月盤を埋め込む）
  work/out/assets/fh-b27-setsuiri.js    節入り日時（1930〜2030年。setsuiri_1900_2100.json から）
  work/out/assets/fh-b27-kyureki.js     旧暦の月の表（1930〜2030年。kyureki_1900_2030.json から月の長さと月番号だけ）
  work/out/html/MMDD.html               ページ（<!-- fh-b27:start --> 〜 <!-- fh-b27:end --> が WordPress に貼る本文。URL は /366uranai/MM-DD/）
  work/reports/affiliate_count.json     （--all のとき）アフィリエイトのリンクが店ごとに何か所入ったか・ボタンを出さなかった数

アフィリエイト：work/out/affiliate_templates.json の店ごとのひな形から、生成時に実リンクを入れる。
  {"rakuten": {"href": "https://af.moshimo.com/…&url={url}", "target": "https://search.rakuten.co.jp/search/mall/{q}/", "impression": "<img …>"},
   "amazon": null, "phone": {"href": "https://px.a8.net/…", "impression": "<img …>"}}
  {q}＝商品名（URLエンコード）、{url}＝target をさらにURLエンコードしたもの。リンクの直後に impression（表示計測の画像）を置く。
  ひな形が無い・空（null）の店のボタンは出さない（仮リンクは作らない）。

材料:
  work/data/materials_366.json（計算値・誕生日もの・記念日・相性・スコア・有名人）
  work/text/<星座英名>.json（文章。形は work/text/_書き方.md の2章。無い日は「（文章は未作成）」）
  work/knowledge/*.md（節気の意味・九星・十干・27宿・マヤ暦・数秘のキーワード表）
"""
import argparse, collections, datetime as dt, glob, html, json, os, re, shutil, sys, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.normpath(os.path.join(HERE, ".."))
DATA = os.path.join(WORK, "data")
KNOW = os.path.join(WORK, "knowledge")
OUT = os.path.join(WORK, "out")
TPL = os.path.join(HERE, "templates")
sys.path.insert(0, HERE)
import calc_kanshi_kyusei as KK  # noqa: E402
from item_cat import item_cat  # noqa: E402
import goods_media as GM  # noqa: E402

WP_ASSET = "/wp-content/uploads/fh-b27/"
# 共通CSS/JSの版（作り直してファイルを上書きしたら変える）。URL に ?v= をつけて、閲覧者のブラウザに古いCSS/JSが残らないようにする
ASSET_VER = "20261012"
FONTS = "https://fonts.googleapis.com/css2?family=Klee+One:wght@400;600&family=Shippori+Mincho:wght@600;800&family=Zen+Kaku+Gothic+New:wght@400;500;700&display=swap"
YEAR_MIN, YEAR_MAX = 1930, 2030  # 2030年まで（改善第1弾：親が赤ちゃんの分を見る）。節入り・旧暦の表も2030年まである
SIGN_EN = {"牡羊座": "aries", "牡牛座": "taurus", "双子座": "gemini", "蟹座": "cancer", "獅子座": "leo",
           "乙女座": "virgo", "天秤座": "libra", "蠍座": "scorpio", "射手座": "sagittarius",
           "山羊座": "capricorn", "水瓶座": "aquarius", "魚座": "pisces"}
SIGN_HIRA = {"牡羊座": "おひつじ座", "牡牛座": "おうし座", "双子座": "ふたご座", "蟹座": "かに座", "獅子座": "しし座",
             "乙女座": "おとめ座", "天秤座": "てんびん座", "蠍座": "さそり座", "射手座": "いて座",
             "山羊座": "やぎ座", "水瓶座": "みずがめ座", "魚座": "うお座"}
ELEM_GOGYO = {"火": "火", "地": "土", "風": "木", "水": "水"}
# 二十四節気 → 季節のイラスト（立春〜穀雨＝春 …）
SEKKI_SEASON = {}
for _i, _n in enumerate(["立春", "雨水", "啓蟄", "春分", "清明", "穀雨", "立夏", "小満", "芒種", "夏至", "小暑", "大暑",
                         "立秋", "処暑", "白露", "秋分", "寒露", "霜降", "立冬", "小雪", "大雪", "冬至", "小寒", "大寒"]):
    SEKKI_SEASON[_n] = ("spring", "summer", "autumn", "winter")[_i // 6]
FIELD_IC = {"仕事": "work", "恋愛": "love", "金運": "money", "健康": "health", "人間関係": "people"}
FIELDS = [("仕事", "仕事運"), ("恋愛", "恋愛運"), ("金運", "金運"), ("健康", "健康運"), ("人間関係", "人間関係")]
DREAM = [("crush", "好きな人が夢に出てきたら？"), ("confession", "告白される夢・する夢の意味は？"),
         ("ex-lover", "元恋人が夢に出てきたら？")]
MARK_CLS = {"◎": "good", "○": "ok", "△": "care"}
MISSING = "（文章は未作成）"
SITE = "https://www.uranai.epoch-compass.com"
HUB = "/366uranai/"  # 親ページ（既存の固定ページ ID 2743「366日生年月日占い」）
GUIDE = HUB + "guide/"  # 説明ページ（固定ページ ID 19839「366日誕生日占い（2027年版）の読み方と計算のしかた」。原稿 work/out/guide_366.html）
# 説明ページ方式（2026-11-11 試験5本）：ここに入れた日付だけ、366本で同じだった説明の文章を短くし、説明ページへのリンクにする。
# 日付ごとに変わる部品（グラフ・表・カレンダー・生まれ年の結果・12か月の◎○△と文・電話占いの箱・Ads2）は変えない。
# 全体に広げるときは None にする（None＝366日すべて説明ページ方式）。
GUIDE_SLIM = {"0429", "0714", "1114", "1218", "0603"}


# 商品枠を絞る（2026-12-20 依頼C・全366ページ。翔太さん 11/26 決定）：True のとき、商品カードは「誕生石（月）」の1つと
# Bizoux（誕生石の専門店）の1行だけ残す。誕生花・守護石・開運アクションのおとも・ラッキーカラーの器・お守りリスト・プレゼントの
# 商品カードと、ほかの A8 の文字リンク（ベルビーフルール・Pascle・Hariqua・ソウ・エクスペリエンス）は出さない。
# 文章（花言葉・石の説明・アイテムとプレゼントの説明）と電話占いの箱は残す。--shop-slim で True にする。
SHOP_SLIM = False


def guide_slim(mmdd):
    return GUIDE_SLIM is None or mmdd in GUIDE_SLIM


def page_url(mmdd):
    """各日のページのURL：/366uranai/MM-DD/（WordPress は数字だけのスラッグを使えないため MM-DD）"""
    return f"{HUB}{mmdd[:2]}-{mmdd[2:]}/"


# ---------------------------------------------------------------- 文字の処理
def esc(s):
    return html.escape(str(s), quote=True)


def inline(s):
    """本文の **太字** → <b>、==マーカー== → <mark class="fh-b27-mk">（先にエスケープ）"""
    s = esc(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"==(.+?)==", r'<mark class="fh-b27-mk">\1</mark>', s)
    return s


def ic(name, extra=""):
    """共通CSSのイラスト（icons.py → fh-b27-icons.css）。飾りなので読み上げない"""
    return f'<i class="fh-b27-ic fh-b27-ic-{name}{(" " + extra) if extra else ""}" aria-hidden="true"></i>'


def h2(n, icon, text, cls=""):
    attr = f' class="{cls}"' if cls else ""
    return f'<h2{attr}><span class="fh-b27-n">{n}</span>{ic(icon, "fh-b27-h2ic")}<span>{text}</span></h2>'


def miss_p():
    return f'<p class="fh-b27-missing">{MISSING}</p>'


def paras(v):
    """文字列（改行で段落）または文字列のリスト → <p>…</p>。無ければ未作成の表示"""
    if not v:
        return miss_p()
    items = v if isinstance(v, list) else str(v).split("\n")
    out = [f"<p>{inline(x.strip())}</p>" for x in items if str(x).strip()]
    return "\n".join(out) if out else miss_p()


def span(v):
    return inline(v) if v else f'<span class="fh-b27-missing">{MISSING}</span>'


def md_label(mmdd):
    return f"{int(mmdd[:2])}月{int(mmdd[2:])}日"


def months_label(ms):
    return "・".join(f"{m}月" for m in sorted(ms))


# ---------------------------------------------------------------- 知識ベースの表
def md_table(path, heading):
    """heading を含む見出しの直後にある表の行（セルのリスト）"""
    lines = open(path, encoding="utf-8").read().split("\n")
    rows, inside = [], False
    for ln in lines:
        if ln.startswith("#"):
            if inside and rows:
                break
            inside = heading in ln
            continue
        if inside and ln.startswith("|"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if set("".join(cells)) <= set("-: "):
                continue
            rows.append(cells)
    return rows[1:]  # 先頭は見出し行


def knowledge():
    k = {}
    k["sekki"] = {r[0]: r[-1] for r in md_table(os.path.join(KNOW, "03_二十四節気・七十二候.md"), "③-1")}
    k["kou_pos"] = {r[3]: r[2] for r in md_table(os.path.join(KNOW, "03_二十四節気・七十二候.md"), "③-2")}
    k["kyuseiKw"] = {i + 1: r[1] for i, r in enumerate(md_table(os.path.join(KNOW, "04_九星気学.md"), "3-1"))}
    k["nikkan"] = {r[0]: f"{r[4]}（{r[5]}）" for r in md_table(os.path.join(KNOW, "05_干支・五行・四柱推命.md"), "1-1. 十干")}
    k["shukuKw"] = {r[0]: r[2] for r in md_table(os.path.join(KNOW, "06_宿曜.md"), "3-1")}
    maya = os.path.join(KNOW, "07_マヤ暦.md")
    k["sealKw"] = {int(r[0]): r[2] for r in md_table(maya, "20の太陽の紋章")}
    k["toneKw"] = {int(r[0]): r[2] for r in md_table(maya, "13の銀河の音")}
    k["lpKw"] = {int(r[0]): r[1] for r in md_table(os.path.join(KNOW, "08_数秘術.md"), "1〜9・11・22・33")}
    k["pdKw"] = {int(r[0]): r[3] for r in md_table(os.path.join(KNOW, "08_数秘術.md"), "パーソナルイヤー・マンス・デーの意味")}
    return k


def stones():
    s = json.load(open(os.path.join(DATA, "src_stones.json"), encoding="utf-8"))["stones"]
    idx = {}
    for x in s:
        idx[x["name"]] = x
        for a in x.get("aka", []):
            idx.setdefault(a, x)
    return idx


def split_stones(txt, idx):
    """「アメシスト・クリソベリル・キャッツアイ」→ カタログにある名前で区切る"""
    tok, out, i = txt.split("・"), [], 0
    while i < len(tok):
        if i + 1 < len(tok) and f"{tok[i]}・{tok[i+1]}" in idx:
            out.append(f"{tok[i]}・{tok[i+1]}")
            i += 2
        else:
            out.append(tok[i])
            i += 1
    return out


# ---------------------------------------------------------------- 共通の値（2027年）
def year_consts():
    t = dt.datetime(2027, 6, 1, 12, 0)
    yi = KK.year_index(t)
    t8 = dt.datetime(2028, 6, 1, 12, 0)
    yi8 = KK.year_index(t8)
    return {
        "eto": KK.kanshi(yi), "eto_yomi": KK.KAN_YOMI[yi % 10] + KK.SHI_YOMI[yi % 12],
        "eto2028": KK.kanshi(yi8), "eto2028_yomi": KK.KAN_YOMI[yi8 % 10] + KK.SHI_YOMI[yi8 % 12],
        "center": KK.honmei(t), "star": KK.KYUSEI[KK.honmei(t)],
        "month_star": [KK.month_star(dt.datetime(2027, m, 15, 12, 0)) for m in range(1, 13)],
    }


def sekki_2027():
    """月ごとの「節」の名前（季節の流れの小見出し）"""
    rows = json.load(open(os.path.join(DATA, "sekki_2027.json"), encoding="utf-8"))
    out = {}
    for r in rows:
        if r.get("sekki_kind") == "節":
            out[int(r["date"][:2])] = r["sekki"]
    return out


def star_rows():
    """2027年の主な星の動き（全ページ共通の部品。planets_2027.json の計算値から）"""
    p = json.load(open(os.path.join(DATA, "planets_2027.json"), encoding="utf-8"))
    rows = []
    for e in p["eclipses"]:
        if "日食" in e["type"]:
            d = dt.datetime.strptime(e["jst_max"], "%Y-%m-%d %H:%M")
            rows.append((d, "good", f"{d.month}月{d.day}日ごろ {e['type']}",
                         f"{e['sign']}で起こる日食（{e['japan']}）。区切りと仕切り直しの合図とされます。"))
    slow = {"木星": "幸運と広がりの星", "土星": "試練と積み重ねの星"}
    moved = set()
    for e in p["ingress"]:
        if e["planet"] in slow and not e["retrograde"]:
            d = dt.datetime.strptime(e["jst"], "%Y-%m-%d %H:%M")
            moved.add(e["planet"])
            rows.append((d, "good", f"{d.month}月{d.day}日ごろ {e['planet']}が{e['to']}へ",
                         f"{slow[e['planet']]}が{e['to']}に移ります。"))
    rows.sort()
    for pl in ("木星", "土星"):
        if pl not in moved:
            sign = p["start_positions"][pl].split()[0]
            rows.append((None, "ok", f"{pl}は一年を通して{sign}", f"{slow[pl]}が、一年じゅう{sign}にとどまります。"))
    return [(c, t, s) for _, c, t, s in rows]


# ---------------------------------------------------------------- 日付の範囲（七十二候・デーカン・星座）
def ranges(mats, keyf):
    order = sorted(mats)
    groups = []
    for k in order:
        key = keyf(mats[k])
        if groups and groups[-1][0] == key:
            groups[-1][1].append(k)
        else:
            groups.append([key, [k]])
    if len(groups) > 1 and groups[0][0] == groups[-1][0]:
        groups[0][1] = groups[-1][1] + groups[0][1]
        groups.pop()
    out = {}
    for key, ks in groups:
        a, b = ks[0], ks[-1]
        if a == b:
            lab = md_label(a)
        elif a[:2] == b[:2]:
            lab = f"{md_label(a)}〜{int(b[2:])}日"
        else:
            lab = f"{md_label(a)}〜{md_label(b)}"
        short = f"{int(a[:2])}/{int(a[2:])}〜{int(b[:2])}/{int(b[2:])}"
        for k in ks:
            out[k] = (lab, short)
    return out


# 一般的に使われている誕生日石・誕生色（突き合わせの記録は data/bday_standard_366.json の note）
STD = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "bday_standard_366.json"), encoding="utf-8"))["days"]


# ---------------------------------------------------------------- 文章JSON
def load_texts(text_dir):
    texts = {}
    for p in sorted(glob.glob(os.path.join(text_dir, "*.json"))):
        try:
            # 2026-10-17：独自に選んだ石・色は「守護石」「ラッキーカラー」と呼ぶ（一般的な誕生日石・誕生色は data/bday_standard_366.json）
            d = json.loads(open(p, encoding="utf-8").read().replace("誕生日石", "守護石").replace("誕生色", "ラッキーカラー"))
        except Exception as e:  # 壊れたファイルでも他の日は作る
            print(f"警告: {p} を読めません: {e}", file=sys.stderr)
            continue
        for k, v in d.items():
            if re.fullmatch(r"\d{4}", k) and isinstance(v, dict):
                texts[k] = v
    return texts


# ---------------------------------------------------------------- アセット
def build_assets(gen):
    adir = os.path.join(OUT, "assets")
    os.makedirs(adir, exist_ok=True)
    # 共通CSS＝本体（fh-b27.css）＋部品（fh-b27-*.css：イラスト・相性診断など）を1本にまとめる
    css = open(os.path.join(TPL, "fh-b27.css"), encoding="utf-8").read()
    for p in sorted(glob.glob(os.path.join(TPL, "fh-b27-*.css"))):
        css += f"\n\n/* ===== {os.path.basename(p)} ===== */\n" + open(p, encoding="utf-8").read()
    open(os.path.join(adir, "fh-b27.css"), "w", encoding="utf-8").write(css)
    js = open(os.path.join(TPL, "fh-b27.js"), encoding="utf-8").read()
    js = js.replace("/*@GEN@*/", "var GEN=" + json.dumps(gen, ensure_ascii=False, separators=(",", ":")) + ";")
    open(os.path.join(adir, "fh-b27.js"), "w", encoding="utf-8").write(js)
    # 節入り（1930〜2030年、各年12個 "MMDDhhmm"）
    st = KK.setsu()
    rows = []
    for y in range(1930, 2031):
        s = ""
        for name in KK.SETSU_ORDER:
            v = st[str(y)][name]  # "YYYY-MM-DD HH:MM"
            assert v[:4] == str(y), (y, name, v)
            s += v[5:7] + v[8:10] + v[11:13] + v[14:16]
        rows.append(s)
    with open(os.path.join(adir, "fh-b27-setsuiri.js"), "w", encoding="utf-8") as f:
        f.write("/* 節入り日時（日本時間）1930〜2030年。各年 小寒・立春・啓蟄・清明・立夏・芒種・小暑・立秋・白露・寒露・立冬・大雪 の順に MMDDhhmm。"
                "出典: work/data/setsuiri_1900_2100.json（calc_sekki.py）*/\n")
        f.write("window.FH_B27_SETSU=" + json.dumps({"y0": 1930, "d": rows}, separators=(",", ":")) + ";\n")
    # 旧暦：1930-01-01 を含む月から 2030-12-31 まで、月ごとに長さ（9=29日/0=30日）と月番号（a-l、閏月は A-L）
    ky = json.load(open(os.path.join(DATA, "kyureki_1900_2030.json"), encoding="utf-8"))
    d0, d1 = dt.date(1930, 1, 1), dt.date(2030, 12, 31)
    d = d0 - dt.timedelta(days=ky[d0.isoformat()][3] - 1)  # 月の1日に戻す
    start, lens, mons = d, "", ""
    while d <= d1:
        y, m, leap, day = ky[d.isoformat()]
        assert day == 1, d
        n = 0
        while True:
            n += 1
            nd = d + dt.timedelta(days=n)
            if nd.isoformat() not in ky or ky[nd.isoformat()][3] == 1:
                break
        if nd.isoformat() not in ky:  # 表の最後の月（2030年12月25日〜）は終わりが表の外。日数は使わない範囲なので30日で閉じる
            n = 30
            nd = d + dt.timedelta(days=30)
        assert n in (29, 30), (d, n)
        lens += "9" if n == 29 else "0"
        mons += (chr(64 + m) if leap else chr(96 + m))
        d = nd
    assert d > d1, f"旧暦の表が {d} で終わっています"
    with open(os.path.join(adir, "fh-b27-kyureki.js"), "w", encoding="utf-8") as f:
        f.write("/* 旧暦の月の表（宿曜の本命宿用）1930〜2030年。s=最初の月の1日（新暦）、len=各月の日数（9=29日・0=30日）、"
                "mon=月番号（a=1月…l=12月、大文字は閏月）。出典: work/data/kyureki_1900_2030.json（calc_kyureki.py）*/\n")
        f.write("window.FH_B27_KYUREKI=" + json.dumps({"s": start.isoformat(), "len": lens, "mon": mons},
                                                       separators=(",", ":")) + ";\n")


# ---------------------------------------------------------------- ページ
AFF_TPL = {}  # work/out/affiliate_templates.json（main で読む）
AFF_COUNT = collections.Counter()  # 店 → 入れたリンクの数
AFF_SKIP = collections.Counter()   # 店 → ひな形が無いため出さなかったボタンの数
SHOP_NAME = {"rakuten": "楽天市場", "yahoo": "Yahoo!ショッピング", "amazon": "Amazon", "phone": "電話占い"}
SHOP_SHORT = {"rakuten": "楽天", "yahoo": "Yahoo!", "amazon": "Amazon"}
GOODS_SHOPS = ["rakuten", "yahoo", "amazon"]  # 商品ボックスの店ボタン（ひな形が空の店＝Amazon は出さない）
AFF_HOSTS = ("af.moshimo.com", "px.a8.net")


def load_aff_templates():
    """ひな形を読む。null・空・href の無い店は入れない（＝その店のボタンは出さない）"""
    p = os.path.join(OUT, "affiliate_templates.json")
    t = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    out = {}
    for shop, v in t.items():
        if shop.startswith("_") or not isinstance(v, dict) or not v.get("href"):
            continue
        host = urllib.parse.urlsplit(v["href"]).hostname
        if host not in AFF_HOSTS:
            raise SystemExit(f"affiliate_templates.json の {shop} のリンク先 {host} は使えません（{'・'.join(AFF_HOSTS)} だけ）")
        if "{url}" in v["href"] and "{q}" not in (v.get("target") or ""):
            raise SystemExit(f"affiliate_templates.json の {shop} に target（{{q}} 入りの遷移先）がありません")
        if not v.get("impression"):
            raise SystemExit(f"affiliate_templates.json の {shop} に impression（表示計測の画像）がありません")
        out[shop] = v
    return out


_DROP = ("小さな", "大きな", "小さい", "大きい", "ゆとりのある", "歩きやすい", "香りのよい", "厚手の", "一人用の", "二人用の", "お気に入りの", "こだわりの", "ふかふかの")
_KEEPNO = ("湯のみ", "きのこ", "のど", "ふきのとう", "のれん", "のし", "のり", "木の実", "の実", "このは", "ののはな", "あのね", "の字", "手のひら", "のびのび")


def norm_q(q):
    """2026-10-20 修正指示書v2 A：検索語を「名詞中心・助詞なし・3語まで」にする（日ごとの queries が無い品名用）"""
    for d in _DROP:
        q = q.replace(d, " " if d.endswith("の") or len(d) > 3 else "")
    keep = {f"\x00{i}\x00": k for i, k in enumerate(_KEEPNO)}
    for ph, k in keep.items():
        q = q.replace(k, ph)
    ws = [w for w in re.split(r"[\sの]+", q) if w]
    for ph, k in keep.items():
        ws = [w.replace(ph, k) for w in ws]
    while len(ws) > 3:
        for g in ("ギフト", "セット", "詰め合わせ"):
            if g in ws:
                ws.remove(g)
                break
        else:
            ws = ws[:3]
    return " ".join(ws) or q


GENERIC_Q = {"グレー", "セット", "ブレスレット", "置物", "ギフト", "小物", "雑貨", "カップ", "ブルー", "レッド", "グリーン", "ピンク", "ホワイト", "ブラック"}


def other_q(shop, q):
    """2026-10-20 修正指示書v2 A/D：ほかの店では商品ページに飛ぶのに、この店だけ検索になるとき、
    検索語を実際の商品名に合う語だけにする（例：ヘリオドール ブレスレット → 商品は粒なので「ヘリオドール」）。
    2026-10-22 点検の指摘：語の途中で切らない（湯のみ→「み」になっていた）。残るのが色・「セット」など1語だけなら、品名を整えた語にする"""
    oth = next((GM.item(o, q) for o in ("rakuten", "yahoo") if o != shop and GM.item(o, q)), None)
    if not oth or not oth.get("name"):
        return q
    name = oth["name"]
    words = norm_q(q).split()
    keep = [w for w in words if w in name]
    if not keep or (len(keep) == 1 and (keep[0] in GENERIC_Q or len(keep[0]) <= 1)):
        return q
    return " ".join(keep)


def aff_href(shop, q):
    """実リンク。{url} には target（{q}＝商品名をURLエンコード）をさらにURLエンコードして入れる"""
    t = AFF_TPL.get(shop)
    if not t:
        return None
    href = t["href"]
    it = GM.item(shop, q) if q else None
    if it and it.get("url") and "{url}" in href:  # 2026-10-16 商品データがあれば、その商品のページへ
        return GM.moshimo_item_href(href, it["url"])
    if "{url}" in href:
        dest = t["target"].replace("{q}", urllib.parse.quote_plus(norm_q(CURQ.get(q) or other_q(shop, q))))
        href = href.replace("{url}", urllib.parse.quote(dest, safe=""))
    return href


def aff_buttons(shops, q, label, cls="fh-b27-btn"):
    """アフィリエイトのボタン。ひな形が無い店は出さない（数だけ数える）。リンクの直後に表示計測の画像。
    2店以上出るときは「楽天市場で見る」「Amazonで見る」のように店名をつける"""
    live = [sh for sh in shops if aff_href(sh, q)]
    for sh in shops:
        if sh not in live:
            AFF_SKIP[sh] += 1
    out = []
    for i, sh in enumerate(live):
        lab = label if len(live) == 1 else f"{SHOP_NAME.get(sh, sh)}で見る"
        c = cls if i == 0 or "fh-b27-ghost" in cls else cls + " fh-b27-ghost"
        AFF_COUNT[sh] += 1
        out.append(f'<a class="{c}" href="{esc(aff_href(sh, q))}" rel="nofollow sponsored" data-aff="{sh}">{esc(lab)}</a>'
                   + AFF_TPL[sh]["impression"])
    return "".join(out)


def shop_buttons(q):
    """商品ボックスの店ボタン（楽天・Yahoo!ショッピング・Amazon のうち、ひな形のある店だけ）。リンクの直後に表示計測の画像"""
    out = []
    for sh in GOODS_SHOPS:
        href = aff_href(sh, q)
        if not href:
            AFF_SKIP[sh] += 1
            continue
        AFF_COUNT[sh] += 1
        verb = "で見る" if GM.item(sh, q) else "で探す"
        out.append(f'<a class="fh-b27-shopbtn fh-b27-shop-{sh}" href="{esc(href)}" rel="nofollow sponsored" data-aff="{sh}">'
                   f'{esc(SHOP_SHORT[sh])}{verb}</a>' + AFF_TPL[sh]["impression"])
    return "".join(out)


# 2026-10-18 本人の改善依頼書：広告枠は1ページ10〜12、同じ商品を2回出さない
USED = set()   # このページで出した検索語
PLAN = {}      # このページで箱にした品（説明文づくり用に out/box_plan.json へ）
CURQ = {}      # このページの品名 → 検索語（data/ad_leads の queries。2026-10-20 第2版 A：表示名と検索語を分ける）
LEADS = {}     # 広告の前に置く本文の説明（data/ad_leads/MMDD.json。2026-10-18 依頼書 4-1）
SLOTS = [0]    # このページの商品枠の数


def ukey(q):
    """同じ商品かどうかの目印（楽天の商品ページ。無ければ検索語）"""
    it = GM.item("rakuten", q) if q else None
    return (it or {}).get("url") or q


def used(q):
    return ukey(q) in USED


def take(q):
    """この検索語の枠を使ってよいか（同じページで同じ商品が2回目なら False）"""
    if not q or used(q):
        return False
    USED.add(ukey(q))
    SLOTS[0] += 1
    return True


PR = '<span class="fh-b27-pr-s">PR</span>'


def load_kou_media():
    """七十二候の挿絵（水彩・AI生成）。data/kou_media.json = {候の名前: 画像URL}（WordPress のメディアに上げたもの）"""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "kou_media.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


KOU_MEDIA = load_kou_media()


A8S = {}  # affiliate_templates.json の a8_shops（A8の専門店のテキスト広告。main で読む）


def load_a8_shops():
    p = os.path.join(OUT, "affiliate_templates.json")
    t = (json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}).get("a8_shops") or {}
    out = {}
    for k, v in t.items():
        if k.startswith("_") or not isinstance(v, dict) or not v.get("href") or not v.get("impression"):
            continue
        if urllib.parse.urlsplit(v["href"]).hostname != "px.a8.net":
            raise SystemExit(f"a8_shops の {k} のリンク先は px.a8.net だけ")
        out[k] = v
    return out


def a8_line(key, lead, label, cap=12):
    """2026-10-22 A8 の専門店へのテキストリンク1行（PR つき）。商品枠に数える。12枠を超えるときは出さない"""
    v = A8S.get(key)
    if not v or SLOTS[0] >= cap:
        return ""
    SLOTS[0] += 1
    AFF_COUNT["a8-" + key] += 1
    return (f'<p class="fh-b27-a8line">{PR}{inline(lead)} '
            f'<a href="{esc(v["href"])}" rel="nofollow sponsored" data-aff="a8-{esc(key)}">{esc(label)} →</a>{v["impression"]}</p>')


def lead_p(t):
    """広告の前に置く本文（2〜3文）。無ければ空"""
    return f'<p class="fh-b27-lead-ad">{inline(t)}</p>' if t else ""


def disp_name(n):
    """2026-10-22 「スギライト ブレスレット」のような検索語の形の品名は、読む人向けに「スギライトのブレスレット」と出す"""
    m = re.fullmatch(r"(\S+) (ブレスレット|ネックレス|ペンダント|ピアス|リング|丸玉|天然石|小物)", n or "")
    return f"{m.group(1)}の{m.group(2)}" if m else n


def shop_box(kind, name, why, cls=""):
    """カエレバ風の小さな商品ボックス：左に品目の絵（自前のSVG）、右に名前・短い説明、下に店ボタン"""
    btns = shop_buttons(name)
    return (f'<div class="fh-b27-shop{(" " + cls) if cls else ""}">'
            f'<div class="fh-b27-shop-pic">{photo_link(name) or ic(item_cat(name))}</div>'
            f'<div class="fh-b27-shop-body"><small>{PR}{esc(kind)}</small><b class="fh-b27-shop-name">{esc(disp_name(name))}</b>'
            + (f'<span class="fh-b27-shop-why">{inline(why)}</span>' if why else "") + f'{GM.price_html(name)}</div>'
            + (f'<div class="fh-b27-shop-btns">{btns}</div>' if btns else "") + '</div>')


LUCKY_CSS = ("<style>.fh-b27 a.fh-b27-luckyteaser{display:flex;flex-direction:column;gap:6px;margin:4px 0 20px;padding:14px 16px;border-radius:12px;"
             "background:var(--p-yellow,#F7E8A8);color:#2E2A26;text-decoration:none;box-shadow:0 4px 12px rgba(0,0,0,.25);transform:rotate(-.4deg)}"
             ".fh-b27 a.fh-b27-luckyteaser small{font-size:12.5px;color:#6B5A2E}"
             ".fh-b27-luckyteaser ul{display:flex;flex-wrap:wrap;gap:8px;list-style:none;margin:0;padding:0}"
             ".fh-b27 .fh-b27-luckyteaser li{margin:0;display:flex;align-items:center;gap:6px;background:#FFFDF6;border-radius:999px;padding:4px 12px 4px 6px;font-weight:700;font-size:14.5px}"
             ".fh-b27 img[data-fh=fh-b27-tz-img]{width:30px;height:30px;border-radius:50%;object-fit:cover;margin:0;background:#fff}"
             ".fh-b27 .fh-b27-luckyteaser li::before{content:none}.fh-b27-luckyteaser li .fh-b27-ic{width:26px;height:26px}"
             ".fh-b27 a.fh-b27-luckyteaser b{font-size:13.5px;color:#8A4B12}"
             ".fh-b27 .fh-b27-mono-btns .fh-b27-shopbtn{font-size:12.5px;padding:4px 10px;min-height:36px}"
             ".fh-b27 a.fh-b27-mono-more{font-size:13px;font-weight:700}"
             ".fh-b27 .fh-b27-shop-pic a.fh-b27-shop-photo{display:block;width:100%;height:100%}"
             ".fh-b27 .fh-b27-shop:has(.fh-b27-shop-photo){grid-template-columns:112px minmax(0,1fr)}"
             ".fh-b27 .fh-b27-shop-pic:has(img){width:112px;height:112px;background:#fff;padding:4px;overflow:hidden;border-radius:10px}"
             ".fh-b27 [data-fh=fh-b27-shop-img]{background-size:contain;aspect-ratio:1/1;background-position:center;background-repeat:no-repeat;display:block;width:100%;height:100%;object-fit:contain;background-color:#fff;border-radius:8px;margin:0}"
             ".fh-b27 .fh-b27-mono-btns{align-items:center}.fh-b27 .fh-b27-mono-btns>a.fh-b27-shop-photo{flex:0 0 84px;width:84px;height:84px}"
             ".fh-b27 .fh-b27-mono-btns>span{display:flex;flex-wrap:wrap;gap:6px}"
             '.fh-b27 .fh-b27-shop>.fh-b27-shop-btns{grid-column:1/-1;margin-top:0}.fh-b27 .fh-b27-shop>.fh-b27-shop-btns a.fh-b27-shopbtn{flex:1 1 0;min-height:42px;font-size:14px}.fh-b27 .fh-b27-shop-prod{display:block;font-size:12px;line-height:1.5;color:#5E5546;margin-top:4px}.fh-b27 .fh-b27-shop-price{display:block;font-size:12.5px;color:#4A3F30;margin-top:2px}.fh-b27 .fh-b27-shop-price b{font-size:16px;color:#B3261E;margin:0 2px}.fh-b27 .fh-b27-shop-price small{font-size:11px;color:#7A6E5C}.fh-b27 .fh-b27-mono-btns .fh-b27-shop-price{flex-basis:100%;margin:0}' + "</style>")


# 2026-10-17 広告の見せ方（色・中盤のピックアップ・高価な石の代わり）
COLOR_KW = [("若葉", "#9CC46B"), ("若草", "#B5CF6B"), ("萌黄", "#A9C25D"), ("水色", "#8EC5E6"), ("空色", "#8EC5E6"), ("桜", "#F5C6D0"),
            ("桃", "#F2A0B4"), ("ピンク", "#F2A0B4"), ("紅", "#C73E5A"), ("朱", "#E2541C"), ("赤", "#C0392B"), ("橙", "#EE8A2E"),
            ("オレンジ", "#EE8A2E"), ("山吹", "#F2A93B"), ("金", "#C9A23A"), ("黄", "#E8C547"), ("緑", "#5E9E5A"), ("翠", "#3E9A7A"),
            ("藍", "#2B4C7E"), ("紺", "#22325B"), ("青", "#3F6FB5"), ("瑠璃", "#2A5CAA"), ("紫", "#7E5AA6"), ("藤", "#A99BCB"),
            ("茶", "#8A5A3B"), ("栗", "#7A4B2A"), ("ベージュ", "#D9C3A0"), ("生成", "#EFE6D2"), ("クリーム", "#F6EBC2"),
            ("銀", "#BFC3C7"), ("灰", "#9A9A9A"), ("グレー", "#9A9A9A"), ("鼠", "#9A9A9A"), ("黒", "#2B2B2B"), ("墨", "#3A3A3A"),
            ("白", "#F4F1EA")]


COLOR_KW += [("グリーン", "#5E9E5A"), ("イエロー", "#E8C547"), ("レッド", "#C0392B"), ("ブルー", "#3F6FB5"), ("パープル", "#7E5AA6"),
             ("ブラウン", "#8A5A3B"), ("ホワイト", "#F4F1EA"), ("ブラック", "#2B2B2B"), ("ゴールド", "#C9A23A"), ("シルバー", "#BFC3C7"),
             ("ネイビー", "#22325B"), ("ターコイズ", "#3AAFA9"), ("ミント", "#98D7C2"), ("ラベンダー", "#B8A6D9"), ("ワイン", "#722F37"),
             ("ボルドー", "#6C2735"), ("カーキ", "#7C7A4A"), ("オリーブ", "#808040"), ("アイボリー", "#F3EBD8"), ("コーラル", "#F28B74"),
             ("サーモン", "#F4A285"), ("ローズ", "#D6667A"), ("スカイ", "#8EC5E6"), ("エメラルド", "#2E9E73"), ("マリン", "#2A5CAA"),
             ("インディゴ", "#2B4C7E"), ("セピア", "#6B4A2B"), ("チョコ", "#5A3A22"), ("キャメル", "#B5835A"), ("テラコッタ", "#C4643F"),
             ("丹", "#C94E3E"), ("錆", "#8C4A33"), ("柿", "#E07B3C"), ("蜜柑", "#EE8A2E"), ("萱", "#C9A86A"), ("草", "#7BA05B"),
             ("苔", "#69821B"), ("鶯", "#928C36"), ("松", "#4A6B4A"), ("竹", "#68A47A"), ("葡萄", "#6C3A5C"), ("小豆", "#96514D"),
             ("鳶", "#95483F"), ("檜皮", "#965036"), ("琥珀", "#BF783A"), ("蜂蜜", "#D9A441"), ("橡", "#7B6C4E"), ("砂", "#D8C9A8"), ("からし", "#D0AF4C"), ("ばら", "#E9546B"), ("たんぽぽ", "#F4D03F"), ("はちみつ", "#D9A441"),
             ("カナリア", "#F2E55C"), ("すみれ", "#7058A3"), ("梔子", "#FFDB4F"), ("蛍", "#C3D825"), ("ヒスイ", "#38B48B"),
             ("れんが", "#B55233"), ("臙脂", "#B94047"), ("常盤", "#007B43"), ("ひよこ", "#F7E07A"), ("麦わら", "#E3C77E")]
_EXACT = None


def _exact_colors():
    """2026-10-22 色の名前 → 色コード（和色大辞典で確かめた七十二候の色・生まれ持ちのラッキーカラー・一般的な誕生色）"""
    global _EXACT
    if _EXACT is None:
        _EXACT = {}
        for fn in ("src_colors_kou01-36.json", "src_colors_kou37-72.json"):
            p = os.path.join(WORK, "data", fn)
            if os.path.exists(p):
                for k in json.load(open(p, encoding="utf-8")).get("kou", []):
                    for c in k.get("colors", []):
                        if c.get("hex_checked") and re.fullmatch(r"#[0-9A-Fa-f]{6}", c.get("hex") or ""):
                            _EXACT.setdefault(c["name"], c["hex"])
        try:
            for v in json.load(open(os.path.join(WORK, "data", "materials_366.json"), encoding="utf-8")).values():
                bc = (v or {}).get("birthday_color") or {}
                parts = (bc.get("note") or "").split("／")
                if bc.get("name") and len(parts) > 1 and re.fullmatch(r"#[0-9A-Fa-f]{6}", parts[1]):
                    _EXACT.setdefault(bc["name"], parts[1])
        except Exception:
            pass
    return _EXACT


def color_hex(name, hx=None):
    if hx and re.fullmatch(r"#[0-9A-Fa-f]{6}", hx):
        return hx
    n0 = re.sub(r"[（(].*", "", name or "").strip()
    ex = _exact_colors()
    if n0 in ex:
        return ex[n0]
    for k, v in COLOR_KW:
        if k in (name or ""):
            return v
    return None


ALT_STONE = [("ハーキマー", None), ("ダイヤモンド", ("ハーキマーダイヤモンド", "水晶の一種で、ダイヤモンドのような透明な輝きを持つ石")),
             ("ルビー", ("ガーネット", "ルビーと同じ深い赤色の石")), ("サファイア", ("アイオライト", "サファイアに似た青紫色の石")),
             ("タンザナイト", ("アイオライト", "タンザナイトに似た青紫色の石")), ("エメラルド", ("ペリドット", "エメラルドと同じ緑色の石")),
             ("アレキサンドライト", ("ラブラドライト", "光の当たり方で色が変わって見える石")), ("パライバ", ("アクアマリン", "明るい水色の石")),
             ("オパール", ("ムーンストーン", "オパールのように光がゆらめく乳白色の石")),
             ("真珠", ("ムーンストーン", "真珠のようなやわらかい光沢の石")), ("パール", ("ムーンストーン", "真珠のようなやわらかい光沢の石"))]


def alt_stone(name):
    """高価な宝石の、手ごろな代わりの石（無ければ None）"""
    for k, v in ALT_STONE:
        if k in (name or ""):
            return v
    return None


def best_q(cands):
    """写真のある検索語を優先して選ぶ"""
    for q in cands:
        if GM.photo(q) and GM.item("rakuten", q):
            return q
    return cands[0]


def pickup(label, name, why, q=None, cls=""):
    """中盤に置く小さなピックアップ（写真・名前・ひとこと・値段・ボタン）。写真が無ければ出さない"""
    if SHOP_SLIM:
        return ""
    q = q or name
    ph = photo_link(q)
    if not ph or used(q):
        return ""
    btns = shop_buttons(q)
    if not btns or not take(q):
        return ""
    return (f'<aside class="fh-b27-pick{(" " + cls) if cls else ""}"><div class="fh-b27-pick-pic">{ph}</div>'
            f'<div class="fh-b27-pick-body"><small>{PR}{esc(label)}</small><b>{esc(name)}</b>'
            f'<span>{inline(why)}</span>{GM.price_html(q, short=True)}</div><div class="fh-b27-shop-btns">{btns}</div></aside>')


def alt_pick(stone):
    a = alt_stone(stone)
    if not a:
        return ""
    alt, why = a
    q = best_q([f"{alt} ブレスレット", f"{alt} 天然石", f"{alt} ネックレス"])
    return pickup(f"{stone}の代わりに", alt, f"本物の{stone}は高価なので、{why}を手ごろなお守りに。", q, "fh-b27-pick-alt")


# 2026-10-17 色ごと・石ごとの「使いまわしの広告パーツ」（その色・石に写真つきの商品が無いときに使う。data/goods_family.json）
_FAM = json.load(open(os.path.join(DATA, "goods_family.json"), encoding="utf-8"))
STONE_MAX = 15000  # これより高い石の商品は出さない（占いのお守りとしては高すぎる）


def fam_of(name, hx):
    """色の名前と色コードから、色の系統（赤・緑・白…）を決める"""
    import colorsys
    n = name or ""
    if any(k in n for k in ("金", "ゴールド", "黄金")):
        return "金"
    if any(k in n for k in ("銀", "シルバー")):
        return "銀"
    hx = color_hex(n, hx)
    if not hx:
        return "白"
    r, g, b = (int(hx[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s_ = colorsys.rgb_to_hls(r, g, b)
    h *= 360
    if l > 0.88 or (s_ < 0.18 and l > 0.75):
        return "白"
    if l < 0.16:
        return "黒"
    if s_ < 0.15:
        return "グレー"
    if 15 <= h < 50 and l < 0.42:
        return "茶"
    if 20 <= h < 55 and l > 0.68 and s_ < 0.55:
        return "ベージュ"
    if h < 12 or h >= 345:
        return "ピンク" if l > 0.7 else "赤"
    if h < 40:
        return "オレンジ"
    if h < 66:
        return "黄"
    if h < 95:
        return "黄緑"
    if h < 165:
        return "緑"
    if h < 200:
        return "水色" if l > 0.5 else "青"
    if h < 245:
        return "紺" if l < 0.33 else ("水色" if l > 0.72 else "青")
    if h < 300:
        return "紫"
    return "ピンク" if l > 0.45 else "赤"


def _ok(q, cap=None):
    it = GM.item("rakuten", q)
    return bool(it and it.get("img") and GM.photo(q) and (cap is None or int(it.get("price") or 0) <= cap))


def color_pick(name, hx):
    """ラッキーカラーの商品：色の系統ごとに決めたマグカップ（使いまわしの広告パーツ。data/goods_family.json）"""
    f = fam_of(name, hx)
    return _FAM["color"][f], f"{f}系のマグを見る"


def color_btns(name, hx):
    q, _ = color_pick(name, hx)
    return mono_btns(q)


STONE_KW = [("ルビー", "赤"), ("スピネル", "赤"), ("ガーネット", "赤"), ("レッド", "赤"), ("ピンク", "ピンク"), ("ローズ", "ピンク"),
            ("パパラチア", "オレンジ"), ("オレンジ", "オレンジ"), ("ゴールデン", "金"), ("ゴールド", "金"), ("イエロー", "黄"),
            ("ペリドット", "黄緑"), ("エメラルド", "緑"), ("グリーン", "緑"), ("翡翠", "緑"), ("琅玕", "緑"), ("ダイオプテーズ", "緑"),
            ("モルダバイト", "緑"), ("マラカイト", "緑"), ("アクア", "水色"), ("トルコ", "水色"), ("ラピス", "青"), ("サファイア", "青"),
            ("ブルー", "青"), ("ソーダライト", "紺"), ("バイオレット", "紫"), ("ラベンダー", "紫"), ("アメジスト", "紫"),
            ("フローライト", "紫"), ("トルマリン", "ピンク"), ("琥珀", "茶"), ("べっ甲", "茶"), ("トパーズ", "茶"), ("スモーキー", "茶"),
            ("アゲート", "茶"), ("パール", "ベージュ"), ("真珠", "ベージュ"), ("オニキス", "黒"), ("マーカサイト", "黒"),
            ("隕石", "グレー"), ("シルバー", "銀"), ("プラチナ", "銀"), ("ダイヤ", "白"), ("ホワイト", "白"), ("クォーツ", "白")]


def stone_fam(name, hx=None):
    if hx:
        return fam_of("", hx)
    for k, f in STONE_KW:
        if k in (name or ""):
            return f
    return "白"


def stone_q(name, hx=None, jewel=False):
    """石の商品：手ごろな値段で写真のある検索語。無ければ石の色の系統のパワーストーン（使いまわし）"""
    cands = [f"{name} ブレスレット", f"{name} 天然石"] + ([f"{name} ネックレス"] if jewel else [])
    for q in cands:
        if _ok(q, STONE_MAX):
            return q
    return _FAM["stone"][stone_fam(name, hx)]


def stone_btns(name, hx=None, jewel=False):
    """石のカードの商品。似た色の別の石を出すときは、そのことをひとこと書く"""
    q = stone_q(name, hx, jewel)
    alt = q.split(" ")[0]
    note = (f'<small class="fh-b27-mono-alt">{esc(name)}は手に入りにくいので、近い色合いの手ごろな石（{esc(alt)}）を紹介します</small>'
            if alt not in name and name not in q else "")
    return note + mono_btns(q)


def mono_stone(name, hx=None, jewel=False):
    """誕生石などのカード用：高い石は「代わりの石」を、ほかのカードと同じ見た目（写真＋ボタン＋値段）で出す"""
    a = alt_stone(name)
    if a:
        alt, why = a
        q = best_q([f"{alt} ブレスレット", f"{alt} 天然石", f"{alt} ネックレス"])
        return (f'<small class="fh-b27-mono-alt">{esc(name)}は高価なので、{esc(why)}（{esc(alt)}）を手ごろなお守りとして紹介します</small>'
                + mono_btns(q))
    return stone_btns(name, hx, jewel)


def flower_q(name):
    q = name + " 花 ギフト"
    return q if _ok(q) else _FAM["flower"]


PICK_CSS = ("<style>"
    ".fh-b27 .fh-b27-pick{display:grid;grid-template-columns:92px minmax(0,1fr);gap:10px 12px;align-items:start;background:var(--p-cream,#F6EEDC);color:#2E2A26;border-radius:12px;padding:12px;margin:14px 0;box-shadow:0 4px 12px rgba(0,0,0,.25)}"
    ".fh-b27 .fh-b27-pick-pic{width:92px;height:92px;background:#fff;border-radius:10px;padding:3px;overflow:hidden}"
    ".fh-b27 .fh-b27-pick-pic a{display:block;width:100%;height:100%}"
    ".fh-b27 .fh-b27-pick-body{display:flex;flex-direction:column;gap:2px;min-width:0}"
    ".fh-b27 .fh-b27-pick-body small{font-size:12.5px;font-weight:700;color:#8A4B12}.fh-b27 .fh-b27-pr-s{margin-left:6px;font-size:10px;border:1px solid #B9A77A;border-radius:3px;padding:0 4px}"
    ".fh-b27 .fh-b27-pick-body b{font-family:'Klee One',cursive;font-size:16.5px;color:#2E2A26}"
    ".fh-b27 .fh-b27-pick-body>span{font-size:13px;line-height:1.6;color:#4A3F30}"
    ".fh-b27 .fh-b27-pick>.fh-b27-shop-btns{grid-column:1/-1;margin:0}.fh-b27 .fh-b27-pick>.fh-b27-shop-btns a.fh-b27-shopbtn{flex:1 1 0;min-height:40px;font-size:14px}"
    ".fh-b27 .fh-b27-pick-alt{background:#EAF1F7}"
    ".fh-b27 .fh-b27-colrow{display:grid;grid-template-columns:46px minmax(0,1fr) 230px;gap:12px;align-items:center;padding:12px 14px;background:var(--deep);border:1.5px dashed var(--line);border-radius:8px}"
    ".fh-b27 .fh-b27-colrow .fh-b27-sw{width:46px;height:46px;box-shadow:0 0 0 3px rgba(255,255,255,.15)}"
    ".fh-b27 .fh-b27-colshop{display:grid;grid-template-columns:64px minmax(0,1fr);gap:8px;align-items:center;background:#fff;border-radius:10px;padding:6px;color:#2E2A26}"
    ".fh-b27 .fh-b27-colshop .fh-b27-pick-pic{width:64px;height:64px;padding:2px}"
    ".fh-b27 .fh-b27-colshop a.fh-b27-btn{display:flex;align-items:center;justify-content:center;width:100%;min-height:38px;font-size:13px;line-height:1.3;padding:4px 8px;margin:0;border-radius:8px;white-space:normal;text-align:center}"
    ".fh-b27 .fh-b27-colshop-np{display:block;background:none;padding:0}"
    ".fh-b27 .fh-b27-colrow .fh-b27-who{display:flex;flex-direction:column}"
    ".fh-b27 .fh-b27-colshop .fh-b27-shop-price{font-size:11.5px}.fh-b27 .fh-b27-colshop .fh-b27-shop-price b{font-size:14px}"
    "@media (max-width:640px){.fh-b27 .fh-b27-colrow{grid-template-columns:46px minmax(0,1fr)}.fh-b27 .fh-b27-colshop{grid-column:1/-1}}"
    ".fh-b27 a.fh-b27-luckyteaser ul{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}"
    ".fh-b27 .fh-b27-luckyteaser li{flex-direction:column;align-items:center;border-radius:12px;padding:8px 6px;text-align:center;gap:4px}"
    ".fh-b27 img[data-fh=fh-b27-tz-img]{width:72px;height:72px;border-radius:10px;object-fit:contain;background:#fff}"
    ".fh-b27 .fh-b27-luckyteaser li .fh-b27-ic{width:56px;height:56px}"
    ".fh-b27 .fh-b27-luckyteaser li em{font-style:normal;font-size:11.5px;color:#B3261E;font-weight:700}"
    ".fh-b27 a.fh-b27-luckyteaser b.fh-b27-tz-go{display:block;margin-top:4px;padding:10px 12px;border-radius:10px;background:#8A4B12;color:#fff;text-align:center;font-size:14.5px}"
    ".fh-b27 a.fh-b27-luckyteaser small.fh-b27-tz-note{text-align:center;color:#6B5A2E;font-size:11.5px}"
    ".fh-b27 .fh-b27-mono-card .fh-b27-mono-btns{margin-top:10px}"
    ".fh-b27 small.fh-b27-mono-alt{display:block;margin-top:10px;font-size:12px;line-height:1.6;color:#5E5546}"
    ".fh-b27 .fh-b27-colrow.fh-b27-colrow-np{grid-template-columns:46px minmax(0,1fr)}"
    ".fh-b27 p.fh-b27-lead-ad{margin:10px 0 8px;font-size:14.5px;line-height:1.85}"
    # 2026-10-22 本人の絶対ルール：淡い色の上に白っぽい文字・濃い色の上に黒っぽい文字を置かない
    ".fh-b27 .fh-b27-monthlist .fh-b27-mark.fh-b27-care{color:#C9C1AC}"
    ".fh-b27 .fh-b27-card dd{color:var(--cream-ink)}.fh-b27 .fh-b27-today h2 .fh-b27-n{color:#6B4E10;border-color:#6B4E10}"
    ".fh-b27 .fh-b27-sticky p,.fh-b27 .fh-b27-sticky span,.fh-b27 .fh-b27-sticky li{color:var(--cream-ink)}"
    ".fh-b27 .fh-b27-kouimg{margin:18px 0 6px;padding:8px 8px 6px;background:#F7F1E3;border:1px solid rgba(232,199,122,.45);border-radius:14px}"
    ".fh-b27 .fh-b27-kouimg [data-fh=fh-b27-kou-img]{display:block;width:100%;aspect-ratio:16/7;border-radius:10px;background-size:cover;background-position:center;background-repeat:no-repeat;background-color:#EFE6D2}"
    ".fh-b27 .fh-b27-kouimg figcaption{margin:6px 2px 0;font-size:12px;line-height:1.6;color:#5E574D;text-align:right}"
    ".fh-b27 .fh-b27-guide b,.fh-b27 .fh-b27-guide strong,.fh-b27 .fh-b27-guide p,.fh-b27 .fh-b27-guide li,.fh-b27 .fh-b27-guide dd,.fh-b27 .fh-b27-guide dt,.fh-b27 .fh-b27-sticky b,.fh-b27 .fh-b27-sticky strong,.fh-b27 .fh-b27-sticky p,.fh-b27 .fh-b27-sticky li,.fh-b27 .fh-b27-sticky dd,.fh-b27 .fh-b27-sticky dt,.fh-b27 .fh-b27-paper b,.fh-b27 .fh-b27-paper strong,.fh-b27 .fh-b27-paper p,.fh-b27 .fh-b27-paper li,.fh-b27 .fh-b27-paper dd,.fh-b27 .fh-b27-paper dt,.fh-b27 .fh-b27-mono-card b,.fh-b27 .fh-b27-mono-card strong,.fh-b27 .fh-b27-mono-card p,.fh-b27 .fh-b27-mono-card li,.fh-b27 .fh-b27-mono-card dd,.fh-b27 .fh-b27-mono-card dt,.fh-b27 .fh-b27-today b,.fh-b27 .fh-b27-today strong,.fh-b27 .fh-b27-today p,.fh-b27 .fh-b27-today li,.fh-b27 .fh-b27-today dd,.fh-b27 .fh-b27-today dt,.fh-b27 .fh-b27-card b,.fh-b27 .fh-b27-card strong,.fh-b27 .fh-b27-card p,.fh-b27 .fh-b27-card li,.fh-b27 .fh-b27-card dd,.fh-b27 .fh-b27-card dt{color:var(--cream-ink)}"
    ".fh-b27 p.fh-b27-a8line{margin:10px 0 4px;font-size:14px;line-height:1.8}.fh-b27 p.fh-b27-a8line a{font-weight:700}.fh-b27 p.fh-b27-a8line .fh-b27-pr-s{margin-right:6px}"
    ".fh-b27 .fh-b27-mono-card p.fh-b27-lead-ad{color:inherit}"
    ".fh-b27 .fh-b27-leadbox{display:flex;flex-direction:column;gap:6px}.fh-b27 .fh-b27-leadbox>p.fh-b27-lead-ad{margin:0;padding:0 2px}"
    ".fh-b27 ul.fh-b27-restitems{margin:8px 0 0;padding-left:1.2em;font-size:14.5px;line-height:1.8}"
    ".fh-b27 .fh-b27-mono-btns>span .fh-b27-pr-s,.fh-b27 .fh-b27-ad small .fh-b27-pr-s,.fh-b27 .fh-b27-shop-body small .fh-b27-pr-s{margin:0 6px 0 0;font-size:10px;border:1px solid #B9A77A;border-radius:3px;padding:0 4px;align-self:center}"
    "</style>")


def photo_link(q):
    """商品の写真（押すと楽天の商品ページへ。写真が無い・楽天の商品が無いときは空）"""
    _it = GM.photo(q) or {}
    tag = GM.img_tag(q, re.sub(r"[【】！!★☆]+", " ", _it.get("name") or q).strip()[:40])
    href = aff_href("rakuten", q) if GM.item("rakuten", q) else (aff_href("yahoo", q) if GM.item("yahoo", q) else None)
    if not tag or not href:
        return ""
    return f'<a class="fh-b27-shop-photo" href="{esc(href)}" rel="nofollow sponsored" tabindex="-1" aria-hidden="true">{tag}</a>'


def mono_btns(q):
    """誕生花・誕生石・誕生日石のカードの下に置く小さな店ボタン（楽天・Yahoo!。ひな形のある店だけ）"""
    if used(q):
        return ""
    b = shop_buttons(q)
    ph = photo_link(q)
    if not b or not take(q):
        return ""
    return (f'<div class="fh-b27-shop-btns fh-b27-mono-btns">{ph}<span>{PR}{b}{GM.price_html(q)}</span></div>' if ph else
            f'<div class="fh-b27-shop-btns fh-b27-mono-btns"><span>{PR}{b}</span></div>')


def koyomi_blocks(text, icons):
    """「暦と星」の長い段落を、話題（季節・星・数）ごとの小さなまとまりに分けて、見出しとアイコンをつける（文章は変えない）"""
    if not text:
        return miss_p()
    sents = [x + "。" for x in re.split(r"(?<=。)", str(text)) if x.strip()]
    sents = [x[:-1] if x.endswith("。。") else x for x in sents]
    def topics(x):
        found = []
        for t, pat in (("num", r"誕生日の数|の数[0-9０-９]|[0-9０-９]の(?:数|思索|力)|ライフパス"),
                       ("star", r"デーカン|太陽|星座|[土金木火水]星|天王星|海王星|冥王星|支配星"),
                       ("season", r"節気|七十二候|[初次末]候|季節|暦の上|立春|春分|夏至|秋分|冬至|沢|雪|霜|花")):
            if re.search(pat, x):
                found.append(t)
        return found

    def topic(x):
        f = topics(x)
        if len(f) >= 3 or (len(f) == 2 and "num" in f and blocks and blocks[-1][0] != "mix" and len(blocks) >= 2):
            return "mix"
        if re.search(r"誕生日の数|の数[0-9０-９]|数[0-9０-９]+[はがの]|ライフパス", x):
            return "num"
        if re.search(r"デーカン|太陽|星座|[土金木火水]星|天王星|海王星|冥王星|支配星", x):
            return "star"
        if re.search(r"節気|七十二候|[初次末]候|季節|暦の上|立春|春分|夏至|秋分|冬至", x):
            return "season"
        return None
    blocks = []
    for x in sents:
        t = topic(x)
        if blocks and (t is None or t == blocks[-1][0]):
            blocks[-1][1].append(x)
        else:
            blocks.append([t or "season", [x]])
    # 同じ話題が2回目に出たら「重ねて読むと」（まとめの文）にし、続くまとまりはつなげる
    seen, fixed = set(), []
    for t, xs in blocks:
        t2 = "mix" if t in seen else t
        seen.add(t)
        if fixed and fixed[-1][0] == t2:
            fixed[-1][1].extend(xs)
        else:
            fixed.append([t2, list(xs)])
    blocks = fixed
    LAB = {"season": "季節のめぐり", "star": "星の位置", "num": "誕生日の数", "mix": "重ねて読むと"}
    out = []
    for t, xs in blocks:
        out.append(f'<div class="fh-b27-kblock fh-b27-k-{t}"><span class="fh-b27-klabel">{ic(icons[t])}{LAB[t]}</span>'
                   f'<p>{inline("".join(xs).replace("。。", "。"))}</p></div>')
    return "\n  ".join(out)


def lcard(href, icon, tone, title, sub):
    """「あわせて読みたい」のカード：上にアイキャッチ（自前のSVG）、下に題と説明"""
    return (f'<a class="fh-b27-lcard" href="{esc(href)}"><span class="fh-b27-eye fh-b27-eye-{tone}">{ic(icon)}</span>'
            f'<span class="fh-b27-lbody"><b>{esc(title)} →</b><small>{esc(sub)}</small></span></a>')


def render(mmdd, mats, texts, ctx, sample=False, updated="2026-10-10"):
    e = mats[mmdd]
    M, D = e["month"], e["day"]
    md = f"{M}月{D}日"
    T = texts.get(mmdd, {})
    fx, yr = T.get("fixed", {}) or {}, T.get("y2027", {}) or {}
    Y = ctx["year"]
    K = ctx["know"]
    sign, en = e["sign"], SIGN_EN[e["sign"]]
    order = ctx["order"]
    no = order.index(mmdd) + 1
    kou_pos = K["kou_pos"].get(e["kou"], "")
    kou_rng = ctx["kou_rng"][mmdd][0]
    dec_rng = ctx["dec_rng"][mmdd][0]
    sign_rng = ctx["sign_rng"][mmdd][1]
    flower = e["flower"]
    st_idx = ctx["stones"]
    bm_list = split_stones(e["birthstone_month"], st_idx)
    bm_first = st_idx.get(bm_list[0], {})
    bd_stone = st_idx.get(e["birthday_stone"]["name"], {})
    std = STD[f"{M:02d}-{D:02d}"]
    col_yomi, col_hex, col_desc = (e["birthday_color"]["note"].split("／") + ["", "", ""])[:3]
    sc = e["scores"]
    warnings = []
    USED.clear()
    SLOTS[0] = 0
    PLAN.clear()
    LEAD = LEADS.get(mmdd, {})
    CURQ.clear()
    CURQ.update(LEAD.get("queries") or {})
    _ck = LEAD.get("check") or {}
    FLOWER_OK = _ck.get("flower_ok", True)  # 誕生花の商品が花の贈り物として合わない日は、商品と説明を出さない
    STONE_OK = _ck.get("stone_ok", True)    # 守護石の商品が石の種類・色と合わない日も同じ
    MUG_OK = _ck.get("mug_ok", False)       # ラッキーカラーの器の色が合わない日・まだ確かめていない日は出さない（2026-10-22）

    title = f"{md}生まれの性格と相性｜{sign}・誕生花・有名人と2027年の運勢"  # 2026-10-15 年の入らない検索向けに日付から始める（本人の決定）
    desc = (f"{md}生まれの性格と2027年の運勢。{sign}・七十二候「{e['kou']}」・誕生花の{flower['flower']}から読む本質と、"
            f"{Y['eto']}・{Y['star']}の年の月ごとの運勢、ラッキーカラー、相性の良い誕生日、同じ誕生日の有名人まで。")

    slim = guide_slim(mmdd)  # 説明ページ方式（GUIDE_SLIM）

    H = []
    a = H.append
    base = [
        {"key": "star", "name": "星座", "color": "#3987e5", "values": sc["astro"]},
        {"key": "num", "name": "数秘", "color": "#d95926", "values": sc["num"]},
        {"key": "gogyo", "name": "暦の五行", "color": "#199e70", "values": sc["gogyo"]},
    ]
    bd27 = e["bday2027"]["date"]
    a(f'<div class="fh-b27" data-m="{M}" data-d="{D}" data-py="{e["py2027"]}" data-gogyo="{ELEM_GOGYO[e["element"]]}" '
      f'data-bday="{int(bd27[5:7])}-{int(bd27[8:])}" data-base="{esc(json.dumps(base, ensure_ascii=False, separators=(",", ":")))}">')
    a('<div class="fh-b27-note">')

    # ヒーロー
    lead_first = e["kou_meaning"].split("。")[0] + "。"
    lead_rest = (f"誕生花は{esc(flower['flower'])}、誕生石は{esc(bm_list[0])}。" if slim
                 else "この頃に生まれた人の、変わらない本質と、2027年の歩き方を読み解きます。")
    # 説明ページ方式のときの短い注記（説明ページへのリンク）。そうでないときは元の文
    mono_how = f'<a href="{GUIDE}#mono">説明ページ</a>' if slim else "ページ下の「この占いについて」"
    aisho_how = (f'太陽の位置どうしの関係と誕生日の数で選んでいます（<a href="{GUIDE}#aisho">選び方</a>）。' if slim
                 else "選び方：生まれた日の太陽の位置どうしの関係と、誕生日の数の組み合わせから選んでいます（くわしくはページ下の「この占いについて」）。")
    a(f'''<header class="fh-b27-hero">
  <div class="fh-b27-kou" aria-hidden="true">{esc(e["kou"])}</div>
  <div class="fh-b27-hero-body">
    <span class="fh-b27-tape">2027年版 誕生日占い</span>
    <p class="fh-b27-title">{md}生まれの性格と<br>2027年の運勢</p>
    <p class="fh-b27-lead">{esc(e["sekki"])}の{esc(kou_pos)}「{esc(e["kou"])}（{esc(e["kou_yomi"])}）」。{esc(lead_first)}{lead_rest}</p>
  </div>
</header>''')
    if KOU_MEDIA.get(e["kou"]):
        a(f'<figure class="fh-b27-kouimg"><span class="" data-fh="fh-b27-kou-img" role="img" aria-label="七十二候「{esc(e["kou"])}」の水彩画" '
          f'style="background-image:url(\'{esc(KOU_MEDIA[e["kou"]])}\')"></span>'
          f'<figcaption>七十二候「{esc(e["kou"])}」のころの風景</figcaption></figure>')

    # 誕生日カード
    card_title = fx.get("card_title") or f"{e['kou']}の生まれ"
    a(f'''<div class="fh-b27-cardwrap">
  <div class="fh-b27-card-outer">
    <div class="fh-b27-card" data-mmdd="{mmdd}" data-label="{M}/{D}" data-no="No.{no:03d} ／ 366" data-title="{esc(card_title)}">
      <div class="fh-b27-card-top"><span class="fh-b27-hand">誕生日カード</span><span>No.{no:03d} ／ 366</span></div>
      <div class="fh-b27-card-name"><span class="fh-b27-d">{M}/{D}</span><span class="fh-b27-t">{esc(card_title)}</span></div>
      <dl>
        <div><dt>星座</dt><dd>{esc(sign)}（第{e["decan"]}）</dd></div>
        <div><dt>七十二候</dt><dd>{esc(e["kou"])}</dd></div>
        <div><dt>誕生花</dt><dd>{esc(flower["flower"])}</dd></div>
        <div><dt>誕生石</dt><dd>{esc(bm_list[0])}</dd></div>
        <div><dt>誕生日の数</dt><dd>{e["birthday_number"]}</dd></div>
        <div><dt>2027年の数</dt><dd>{e["py2027"]}</dd></div>
        <div><dt>2027年</dt><dd>{esc(Y["eto"])}</dd></div>
        <div><dt>2027年の中宮</dt><dd>{esc(Y["star"])}</dd></div>
      </dl>
      <a class="fh-b27-btn" href="#" data-fh-action="save-card">カードを画像で保存</a>
    </div>
  </div>
</div>''')
    if e["sign_border"]:
        other = "・".join(e["sign_border_other"])
        a(f'<p class="fh-b27-signnote">{md}は星座の境目の日です。生まれた年と時刻によっては<b>{esc(other)}</b>の場合があります（太陽が星座を移る時刻は年によって違うため）。</p>')

    # 生まれ年
    yb_note = ('生まれ年を選ぶと、<a href="#b27-year">九星・四柱推命など</a>の結果も出ます（送信しません）。' if slim
               else '生まれ年を選ぶと、<a href="#b27-year">九星・四柱推命・宿曜など</a>の結果も出ます（任意・送信しません）。')
    a(f'''<div class="fh-b27-yearbar" id="b27-yearbar">
  <div class="fh-b27-pick"><label for="fh-b27-y">生まれ年（任意）</label><select id="fh-b27-y" data-fh-year></select></div>
  <p class="fh-b27-small">{yb_note}</p>
</div>
<div class="fh-b27-yfloat" id="fh-b27-yfloat" hidden><label><span>生まれ年</span><select data-fh-year aria-label="生まれ年（画面下の選択欄）"></select></label></div>''')

    # 目次
    a(f'''<nav class="fh-b27-toc" aria-label="目次"><details>
  <summary><strong>このページの目次</strong>（タップで開く）</summary>
  <ol>
    <li><a href="#b27-nature">{md}生まれの性格（ずっと変わらない本質）</a>
      <ol>
        <li><a href="#b27-koyomi">この日の暦と星</a></li>
        <li><a href="#b27-mono">誕生花・誕生石・記念日</a></li>
        <li><a href="#b27-aisho">相性の良い誕生日</a></li>
        <li><a href="#b27-famous">同じ誕生日の有名人</a></li>
      </ol>
    </li>
    <li><a href="#b27-2027">2027年の運命</a>
      <ol>
        <li><a href="#b27-field">仕事・恋愛・金運・健康・人間関係</a></li>
        <li><a href="#b27-graph">占いごとの月別グラフ</a></li>
        <li><a href="#b27-month">12か月の運勢</a></li>
        <li><a href="#b27-omamori">ラッキーカラー・ラッキーアイテム</a></li>
        <li><a href="#b27-gift">誕生日プレゼント</a></li>
      </ol>
    </li>
    <li><a href="#b27-today">{esc(ctx["bday_label"])}の運勢</a></li>
    <li><a href="#b27-year">生まれ年でわかること（九星・四柱推命・宿曜・マヤ暦）</a></li>
    <li><a href="#b27-bio">2027年バイオリズムカレンダー</a></li>
    <li><a href="#b27-next">2028年に向けて</a></li>
  </ol>
</details></nav>''')

    # ===== 第1部
    a('<div class="fh-b27-part">\n  <div class="fh-b27-partlabel">第1部 ずっと変わらない本質</div>')
    st = fx.get("strengths") or []
    ca = fx.get("cautions") or []
    a(f'''<section class="fh-b27-sec" id="b27-nature">
  {h2(1, "nature", f"{md}生まれの性格")}
  {paras(fx.get("personality"))}
  <div class="fh-b27-stickies">
    <div class="fh-b27-sticky fh-b27-y"><strong>いいところ</strong><span>{"／".join(inline(x) for x in st) if st else MISSING}</span></div>
    <div class="fh-b27-sticky fh-b27-b"><strong>気をつけたいところ</strong><span>{"／".join(inline(x) for x in ca) if ca else MISSING}</span></div>
  </div>
  <div class="fh-b27-soul">
    <h3>魂のメッセージ</h3>
    {paras(fx.get("soul_message"))}
  </div>
  <a class="fh-b27-next" href="/kokoro/">{ic("kokoro", "fh-b27-nextic")}<span><small>性格をもっと深く知りたい人へ</small><b>心コンパスでエニアグラム・ビッグファイブを試す →</b></span></a>
</section>''')
    # 2026-10-16 ラッキーアイテムの予告（ページの下まで読まなくても、お守りリストがあることがわかるように。広告ではなくページ内の案内）
    _its = [x.get("name", "") for x in ((yr.get("amulet") or {}).get("items") or []) if x.get("name")]
    if _its:
        def _pr(x):
            return ""  # 2026-10-18 値段の表示はやめた（依頼書 3-3 B案）
        _chips = "".join(f'<li>{GM.img_tag(x, "", "fh-b27-tz-img") or ic(item_cat(x))}<span>{esc(x)}</span>{_pr(x)}</li>' for x in _its[:3])
        a(LUCKY_CSS)
        a(PICK_CSS)
        a(f'''<a class="fh-b27-luckyteaser" href="#b27-omamori"><small>{md}生まれの2027年のラッキーアイテム</small><ul>{_chips}</ul><b class="fh-b27-tz-go">▼ 残り{len(_its) - min(3, len(_its))}つのアイテムと2027年のラッキーカラーを見る</b><small class="fh-b27-tz-note">このページの下の「2027年のお守りリスト」へ移動します</small></a>''')

    # 2 暦と星
    sekki_dd = K["sekki"].get(e["sekki"], "")
    if e.get("sekki_day"):
        sekki_dd = f"暦の上では、この日が「{e['sekki_day']}」の始まりの日です（年によって1日前後します）。" + sekki_dd
    kou_dd = e["kou_meaning"]
    if e.get("kou_border") and e.get("kou_alt"):
        kou_dd += f"（生まれた年によっては「{'」「'.join(e['kou_alt'])}」の時期に当たります）"
    bn = e["birthday_number_info"]
    bn_dd = f"「{bn['keyword']}」の数。" + bn["text"].split("。")[0] + "。"
    season = SEKKI_SEASON.get(e["sekki"], "spring")

    def kdd(text):
        """最初の一文を「ひとこと要約」として強調し、残りを続ける"""
        t = str(text)
        i = t.find("。")
        if 0 < i < len(t) - 1:
            return f'<b class="fh-b27-sum">{esc(t[:i + 1])}</b>{esc(t[i + 1:])}'
        return f'<b class="fh-b27-sum">{esc(t)}</b>'
    a(f'''<section class="fh-b27-sec" id="b27-koyomi">
  {h2(2, "koyomi", f"{md}の暦と星")}
  {koyomi_blocks(fx.get("koyomi"), {"season": season, "star": en, "num": "suhi", "mix": "stars"})}
  <dl class="fh-b27-koyomi fh-b27-kcards">
    <div class="fh-b27-kc-season">{ic(season, "fh-b27-kcic")}<dt><b>{esc(e["sekki"])}</b>二十四節気</dt><dd>{kdd(sekki_dd)}</dd></div>
    <div class="fh-b27-kc-kou">{ic(season, "fh-b27-kcic")}<dt><b>{esc(e["kou"])}</b>七十二候（{kou_rng}ごろ）</dt><dd>{kdd(kou_dd)}</dd></div>
    <div class="fh-b27-kc-star">{ic(en, "fh-b27-kcic")}<dt><b>{esc(sign)}・第{e["decan"]}デーカン</b>星座（{dec_rng}ごろ）</dt><dd>{kdd(e["decan_meaning"])}</dd></div>
    <div class="fh-b27-kc-num">{ic("suhi", "fh-b27-kcic")}<dt><b>{e["birthday_number"]}</b>誕生日の数（数秘）</dt><dd>{kdd(bn_dd)}</dd></div>
  </dl>
</section>''')

    # 3 誕生日もの・記念日
    def sw(hexv):
        return f'<span class="fh-b27-mono-sw" style="background:{esc(hexv)}"></span>' if hexv and re.fullmatch(r"#[0-9A-Fa-f]{6}", hexv) else ""
    # 2026-10-22 説明文は、直後に商品が出るときだけ（商品が出ないのに「リンク先は〜」が残らないように）
    _fl_box = mono_btns(flower_q(re.sub(r"[（(].*", "", flower["flower"]))) if FLOWER_OK and not SHOP_SLIM else ""
    _fl_html = (lead_p(LEAD.get("flower")) + _fl_box) if _fl_box else ""
    _ds_box = mono_stone(e["birthday_stone"]["name"], bd_stone.get("color_hex")) if STONE_OK and not SHOP_SLIM else ""
    _ds_html = (lead_p(LEAD.get("stone")) + _ds_box) if _ds_box else ""
    _a8_fl = "" if _fl_box or SHOP_SLIM else a8_line("bellebeaufleur", "誕生花そのものの商品は見つからなかったので、季節の花を贈るなら花ギフトの専門店からどうぞ。", "ベルビーフルールで花ギフトを見る")
    _a8_bs = a8_line("bizoux", f"{M}月の誕生石をジュエリーで持つなら、誕生石の専門店も見てみてください。", f"Bizoux（ビズー）で{M}月の誕生石を見る")
    _a8_ds = "" if _ds_box or SHOP_SLIM else a8_line("pascle", "天然石のブレスレットを探すなら、パワーストーンの専門店も。石の種類や色から選べます。", "Pascle（パスクル）で天然石を見る")
    a(f'''<section class="fh-b27-sec" id="b27-mono">
  {h2(3, "mono", f"{md}の誕生花・誕生石・誕生日石・誕生色")}
  <div class="fh-b27-mono">
    <div class="fh-b27-mono-card fh-b27-mc-flower">{ic("flower", "fh-b27-mcic")}<small>誕生花</small><b>{esc(flower["flower"])}</b><p>花言葉は「{esc(flower["hanakotoba"])}」。</p><span class="fh-b27-src">出典：日本花普及センター「誕生花」一覧</span>{_fl_html or _a8_fl}</div>
    <div class="fh-b27-mono-card fh-b27-mc-stone">{sw(bm_first.get("color_hex"))}<small>誕生石（{M}月）</small><b>{esc(e["birthstone_month"])}</b><p>{esc(bm_first.get("meaning", ""))}</p><a class="fh-b27-mono-more" href="/birthstone/#b27-bs-m{M:02d}">{M}月の誕生石をくわしく →</a>{mono_stone(bm_list[0], bm_first.get("color_hex"), True)}{_a8_bs}</div>
    <div class="fh-b27-mono-card fh-b27-mc-dstone"><small>誕生日石（{md}）</small><b>{esc(std["stone"])}</b><p>{md}の誕生日石として、多くの一覧で紹介されている石です。</p><a class="fh-b27-mono-more" href="/birthstone/#b27-bs-days">366日の誕生日石の一覧 →</a></div>
    <div class="fh-b27-mono-card fh-b27-mc-color">{sw(std["color_hex"])}<small>誕生色（{md}）</small><b>{esc(std["color"])}</b><p>{md}の誕生色として、多くの一覧で紹介されている色です。</p></div>
    <div class="fh-b27-mono-card fh-b27-mc-dstone fh-b27-mc-own">{sw(bd_stone.get("color_hex"))}<small>守護石（当サイト独自）</small><b>{esc(e["birthday_stone"]["name"])}</b><p>{esc(e["birthday_stone"]["note"])}</p>{_ds_html or _a8_ds}</div>
    <div class="fh-b27-mono-card fh-b27-mc-color fh-b27-mc-own">{sw(col_hex)}<small>生まれ持ちのラッキーカラー（当サイト独自）</small><b>{esc(e["birthday_color"]["name"])}（{esc(col_yomi)}）</b><p>{esc(col_desc)}。2027年のラッキーカラーは<a href="#b27-omamori">お守りリスト</a>にあります。</p></div>
  </div>
  {paras(fx.get("items"))}
  <p class="fh-b27-small">誕生日石と誕生色は、ネットや本で広く使われている一覧に合わせています（もとは斉藤貴子『366日誕生石の本』、野村順一『誕生色事典』とされます）。守護石とラッキーカラーは、その日の星と七十二候からこのサイトが独自に選んだものです（決め方は{mono_how}）。</p>''')
    evs = e.get("events") or []
    if evs:
        a(f'  <h3>{md}の記念日・できごと</h3>\n  <div class="fh-b27-rows">')
        for ev in evs:
            m = re.match(r"^(\d{3,4})年[。、]?", ev["text"])
            yl = f"{m.group(1)}年" if m else "毎年"
            body = ev["text"][m.end():] if m else ev["text"]
            a(f'    <div class="fh-b27-row"><span class="fh-b27-year">{yl}</span><div class="fh-b27-who"><b>{esc(ev["title"])}</b><small>{esc(body)}</small></div></div>')
        a("  </div>")
        if fx.get("events_note"):
            a("  " + paras(fx.get("events_note")))
    elif fx.get("events_note"):
        a(f"  <h3>{md}のころの季節の話題</h3>\n  " + paras(fx.get("events_note")))
    a("</section>")

    # 4 相性
    def compat_list(src, txt):
        tmap = {c.get("mmdd"): c.get("text") for c in (txt or []) if isinstance(c, dict)}
        out = []
        for c in src:
            o = mats[c["mmdd"]]
            out.append(f'<li><a class="fh-b27-chip" href="{page_url(c["mmdd"])}">{ic(SIGN_EN[o["sign"]])}<span>{md_label(c["mmdd"])}</span><i class="fh-b27-arrow" aria-hidden="true">→</i></a>'
                       f'<small>{esc(o["sign"])}・誕生日の数{o["birthday_number"]}</small>'
                       f'<span class="fh-b27-why">{span(tmap.get(c["mmdd"]))}</span></li>')
        return "\n          ".join(out)
    a(f'''<section class="fh-b27-sec" id="b27-aisho">
  {h2(4, "compat", "相性の良い誕生日・気をつけたい誕生日")}
  <div class="fh-b27-two fh-b27-compat">
    <div class="fh-b27-box fh-b27-box-good">
      <strong>相性の良い誕生日</strong>
      <ul>
          {compat_list(e["compat_good"], fx.get("compat_good"))}
      </ul>
    </div>
    <div class="fh-b27-box fh-b27-box-care">
      <strong>気をつけたい誕生日</strong>
      <ul>
          {compat_list(e["compat_bad"], fx.get("compat_bad"))}
      </ul>
    </div>
  </div>
  <p class="fh-b27-small">{aisho_how}</p>
  <div class="fh-b27-nexts"><a class="fh-b27-next" href="/compatibility/">{ic("compat", "fh-b27-nextic")}<span><small>人生予報</small><b>2人の誕生日で相性を見る →</b></span></a><a class="fh-b27-next" href="/enmusubi/pair/">{ic("love", "fh-b27-nextic")}<span><small>縁結び診断室</small><b>ご縁の相性診断 →</b></span></a><a class="fh-b27-next" href="/mbti-compatibility/">{ic("mbti", "fh-b27-nextic")}<span><small>人生予報</small><b>MBTI相性占い →</b></span></a></div>
</section>''')

    # 5 有名人
    _fy_p = os.path.join(WORK, "data", "famous_years", f"{mmdd}.json")
    _fy = (json.load(open(_fy_p, encoding="utf-8")).get("years") or {}) if os.path.exists(_fy_p) else {}
    _fy = dict(_fy)
    for _n, _v in (json.load(open(os.path.join(WORK, "data", "famous_years_manual.json"), encoding="utf-8")).get(mmdd) or {}).items():
        _fy.setdefault(_n, _v[0])

    def fam(lst):
        # 2026-10-22 修正指示書v2 F：生年（出典：日本語版ウィキペディアの日付のページ「誕生日」の節。data/famous_years/）
        def _yr(n):
            y = _fy.get(n)
            if isinstance(y, str) and y.startswith("紀元前"):
                return f"（{y}年）"
            return f"（{y}年）" if isinstance(y, int) else ""
        return "\n        ".join(f'<li>{esc(p["name"])}{_yr(p["name"])}<small>{esc(p["job"])}</small></li>' for p in lst) or "<li>—</li>"
    a(f'''<section class="fh-b27-sec" id="b27-famous">
  {h2(5, "famous", f"{md}生まれの有名人")}
  {paras(fx.get("famous_note"))}
  <div class="fh-b27-two fh-b27-famous">
    <div class="fh-b27-box fh-b27-paper">
      <strong>日本</strong>
      <ul>
        {fam(e["famous"]["jp"])}
      </ul>
    </div>
    <div class="fh-b27-box fh-b27-paper fh-b27-paper-b">
      <strong>海外</strong>
      <ul>
        {fam(e["famous"]["world"])}
      </ul>
    </div>
  </div>
  {'<p class="fh-b27-small">生まれた年は、日本語版ウィキペディアの日付のページ（「誕生日」の節）か、その人の記事で確かめられた人だけ書いています。</p>' if _fy else ''}
</section>''')
    a("</div>")
    a("<!--Ads1-->")  # WP QUADS の広告位置1：第1部の終わり（カード・付箋の外）

    # ===== 第2部
    a('<div class="fh-b27-part">\n  <div class="fh-b27-partlabel">第2部 2027年の運勢</div>')
    a(f'''<section class="fh-b27-sec" id="b27-2027">
  {h2(6, "fate", "2027年の運命")}
  {paras(yr.get("fate"))}
  <div class="fh-b27-peaks">
    <div class="fh-b27-peak fh-b27-peak-up"><small>山場の月（よい順）</small><b>{months_label(e["peak_months"])}</b></div>
    <div class="fh-b27-peak fh-b27-peak-low"><small>慎重にしたい月（この1年の中で低め）</small><b>{months_label(e["low_months"])}</b></div>
    <p class="fh-b27-small">3つの占いを重ねた結果です（<a href="#b27-graph">月別グラフ</a>）。12か月の表の◎○△は366日全体と比べた印なので、慎重にしたい月が○のこともあります。</p>
  </div>
  <div class="fh-b27-guide">
    <h3>天からの導き</h3>
    {paras(yr.get("guidance"))}
  </div>
</section>''')

    fields_txt = yr.get("fields") or {}
    a(f'<section class="fh-b27-sec" id="b27-field">\n  {h2(7, "graph", "分野別の運勢")}')
    dream = DREAM[(no - 1) % len(DREAM)]
    for key, lab in FIELDS:
        fm = e.get("field_marks", {}).get(key, "○")
        cls = {"◎": "good", "○": "ok", "△": "care"}[fm]
        a(f'  <div class="fh-b27-fcard fh-b27-f-{FIELD_IC[key]}">\n  <h3>{ic(FIELD_IC[key], "fh-b27-h3ic")}{lab} <span class="fh-b27-mark fh-b27-{cls}">{fm}</span></h3>\n'
          f'  <p class="fh-b27-fieldmeta"><span>良い月 <b>{e.get("field_peak_use", e["field_peak"])[key]}月</b></span><span>慎重な月 <b>{e.get("field_low_use", e["field_low"])[key]}月</b></span></p>')
        a("  " + paras(fields_txt.get(key)))
        if key == "恋愛":
            a(f'  <p class="fh-b27-small"><a href="/dream/keyword/{dream[0]}/">{dream[1]}（夢解き図鑑）→</a></p>')
        a("  </div>")
    _am_items = ((yr.get("amulet") or {}).get("items") or [])
    _pool = [_am_items[i] for i in (1, 3, 4, 5, 2, 0) if i < len(_am_items) and GM.photo(_am_items[i].get("name", "")) and GM.item("rakuten", _am_items[i].get("name", ""))]
    a("</section>")  # 2026-10-18 ここの商品ピックアップはやめた（お守りリストと重複するため）

    a(f'''<section class="fh-b27-sec" id="b27-grow">
  {h2(8, "grow", "2027年の成長と衰え")}
  <div class="fh-b27-stickies fh-b27-stickies-2">
    <div class="fh-b27-sticky fh-b27-y"><h3 class="fh-b27-sth">成長（伸ばしたいこと）</h3><span>{span(yr.get("growth"))}</span></div>
    <div class="fh-b27-sticky fh-b27-b"><h3 class="fh-b27-sth">衰え（気をつけたいこと）</h3><span>{span(yr.get("decline"))}</span></div>
  </div>
</section>''')

    rows = "\n    ".join(f'<div class="fh-b27-row"><span class="fh-b27-mark fh-b27-{c}">☆</span><div class="fh-b27-who"><b>{esc(t)}</b><small>{esc(s)}</small></div></div>'
                         for c, t, s in ctx["stars"])
    a(f'''<section class="fh-b27-sec" id="b27-eto">
  {h2(9, "stars", "2027年の干支・九星・星の動き")}
  <div class="fh-b27-topic"><h3>{ic("eto", "fh-b27-h3ic")}{esc(Y["eto"])}（{esc(Y["eto_yomi"])}）の年</h3>
  {paras(yr.get("eto"))}
  <p><a href="/unsei-2027/eto/">生まれ年の十二支別に、2027年の運勢を見る →</a></p></div>
  <div class="fh-b27-topic"><h3>{ic("kyusei", "fh-b27-h3ic")}{esc(Y["star"])}が中宮に入る年</h3>
  {paras(yr.get("kyusei"))}
  <p><a href="/kyusei/unsei-2027/">本命星別の2027年の運勢（総合・恋愛・仕事・金運と月ごとの吉方位）を見る →</a></p>
  <p><a href="/unsei-2027/suhi/#su-{e["py2027"]}">この誕生日の2027年の数は「{e["py2027"]}」。数秘術で見る2027年の運勢へ →</a></p></div>
  <h3>{ic("stars", "fh-b27-h3ic")}2027年の主な星の動き</h3>
  <div class="fh-b27-rows">
    {rows}
  </div>
  {paras(yr.get("stars"))}
</section>''')

    seas = yr.get("seasons") or []
    sk = ctx["setsu_by_month"]
    tl = []
    for i, (lab, col, sic) in enumerate([("冬 1〜3月", "#9FB8E8", "winter"), ("春 4〜6月", "#8FC7A0", "spring"), ("夏 7〜9月", "#E9A07A", "summer"), ("秋冬 10〜12月", "#C9A0F0", "autumn")]):
        names = "・".join(sk.get(m, "") for m in range(i * 3 + 1, i * 3 + 4))
        body = inline(seas[i]) if i < len(seas) and seas[i] else f'<span class="fh-b27-missing">{MISSING}</span>'
        tl.append(f'<div class="fh-b27-tl-{sic}"><i style="background:{col}"></i><b>{ic(sic, "fh-b27-h3ic")}{lab}<small>{names}</small></b><p>{body}</p></div>')
    a(f'<section class="fh-b27-sec" id="b27-season">\n  {h2(10, "season", "季節ごとの流れ")}\n  <div class="fh-b27-tl">\n    '
      + "\n    ".join(tl) + "\n  </div>\n</section>")

    gg = ELEM_GOGYO[e["element"]]
    if slim:
        g_intro = f'{md}生まれの2027年を、西洋占星術・数秘術（2027年の数「{e["py2027"]}」）・暦の五行（{esc(sign)}の「{gg}」）の3つで月ごとに重ねました。'
        g_howto = f'  <p class="fh-b27-small">線がそろって上がる月が追い風の月です。それぞれの線の出し方は<a href="{GUIDE}#line">説明ページ</a>にまとめています。</p>'
    else:
        g_intro = "西洋占星術・数秘術・暦の五行の3つで、2027年の月ごとの運気を出して重ねました。線がそろって上がる月は「どの占いで見ても追い風」の月です。"
        g_howto = f'''  <h3>それぞれの線の出し方</h3>
  <dl class="fh-b27-koyomi fh-b27-howto">
    <div><dt><b>星座</b>西洋占星術</dt><dd>2027年の毎日の太陽・金星・火星・木星・土星の位置と、{md}生まれの太陽の位置との関係を月ごとにまとめた点です。調和の関係が多い月ほど高くなります。</dd></div>
    <div><dt><b>数秘</b>数秘術</dt><dd>2027年の数「{e["py2027"]}」に月を足した「月の数」で判定。始まり・表現・実りの月は高く、見直し・締めくくりの月は低めです。</dd></div>
    <div><dt><b>暦の五行</b>干支</dt><dd>その月の干支の五行と、{esc(sign)}の「{gg}」の関係で判定。{gg}を生む月は高く、{gg}を抑える月は低くなります。</dd></div>
    <div><dt><b>九星・バイオリズム</b>生まれ年を選んだとき</dt><dd>九星は、月ごとの九星とあなたの本命星の五行の関係。バイオリズムは、身体・感情・知性の月平均です。</dd></div>
    <div><dt><b>総合</b>平均</dt><dd>表示している線の平均。下の◎○△は、生まれ年を選ばないときの総合で決めています。</dd></div>
  </dl>'''
    a(f'''<section class="fh-b27-sec" id="b27-graph">
  {h2(11, "graph", "占いごとの月別グラフ")}
  <p>{g_intro}</p>
  <div class="fh-b27-ypick"><label>{ic("year")}<span>生まれ年</span><select data-fh-year aria-label="生まれ年"></select></label><span class="fh-b27-ypick-note" data-fh-yearnote></span></div>
  <div class="fh-b27-leg" id="fh-b27-leg" role="group" aria-label="グラフに表示する占い"></div>
  <div class="fh-b27-chart" id="fh-b27-chart"></div>
  <details class="fh-b27-table"><summary>数値を表で見る</summary><div id="fh-b27-tbl"></div></details>
{g_howto}
</section>''')

    # 12 12か月
    marks, tot = sc["marks"], sc["total"]
    months = yr.get("months") or []
    grid = "\n    ".join(f'<div class="fh-b27-mg-{MARK_CLS.get(marks[i], "ok")}"><span>{i+1}月</span><b class="fh-b27-mark fh-b27-{MARK_CLS.get(marks[i], "ok")}">{marks[i]}</b><small>{tot[i]}</small></div>' for i in range(12))
    care = [i + 1 for i in range(12) if marks[i] == "△"]
    first_care = care[0] if care else 12  # 電話占いの案内は、最初の△の月（続く△の月はまとめて）の直後に1か所
    while first_care < 12 and marks[first_care] == "△":
        first_care += 1
    phone = aff_buttons(["phone"], "", "電話占いで相談してみる", "fh-b27-btn fh-b27-ghost")
    ad = f'''<div class="fh-b27-ad">
    <small>{PR}△の月に迷ったら</small>
    <p>{months_label(care) if care else "流れが重く感じる月"}のように流れが重い月は、人に話すだけで整理がつくことがあります。占い師に直接相談できる電話占いも選択肢のひとつです。</p>
    {phone}
  </div>''' if phone else ""  # ひな形が無いときは案内ごと出さない
    ml1, ml2 = [], []
    for i in range(12):
        body = inline(months[i]) if i < len(months) and months[i] else f'<span class="fh-b27-missing">{MISSING}</span>'
        (ml1 if i + 1 <= first_care else ml2).append(
            f'<div class="fh-b27-ml-{MARK_CLS.get(marks[i], "ok")}"><b>{i+1}月</b><span class="fh-b27-mark fh-b27-{MARK_CLS.get(marks[i], "ok")}">{marks[i]}</span><span>{body}</span></div>')
    a(f'''<section class="fh-b27-sec" id="b27-month">
  {h2(12, "month", "12か月の運勢")}
  <div class="fh-b27-months" aria-label="月ごとの調子">
    {grid}
  </div>
  <div class="fh-b27-monthlist">
    {"".join(ml1)}
  </div>
  {ad}''')
    if ml2:
        a(f'  <div class="fh-b27-monthlist">\n    {"".join(ml2)}\n  </div>')
    if slim:
        a(f'  <p class="fh-b27-small">◎ とても良い ／ ○ 良い ／ △ 慎重に（<a href="{GUIDE}#mark">決め方</a>）</p>\n</section>')
    else:
        a('  <p class="fh-b27-small">◎ とても良い ／ ○ 良い ／ △ 慎重に。数字は上のグラフの「総合」で、366日×12か月の総合点の上位4分の1を◎、下位4分の1を△にしています。</p>\n</section>')
    a("<!--Ads2-->")  # WP QUADS の広告位置2：12か月の運勢の後

    # 13 開運アクション
    acts = yr.get("actions") or []
    if acts:
        _cands = [(it.get("name", ""), it.get("name", "")) for it in _am_items]
        _flw = re.sub(r"[（(].*", "", flower["flower"])
        def _act_pick(x):
            t = x.get("title", "") + x.get("text", "")
            stn_n = ((yr.get("amulet") or {}).get("stone") or {}).get("name", "")
            if stn_n and stn_n in x.get("title", ""):
                return "" if alt_stone(stn_n) else pickup("この行動のおともに（あなたの守護石）", stn_n, "", stone_q(stn_n, (st_idx.get(stn_n) or {}).get("color_hex")))
            if _flw and _flw in x.get("title", ""):
                return pickup("この行動のおともに（あなたの誕生花）", _flw, f"{md}の誕生花。", flower_q(_flw))
            for nm, q in _cands:
                core = nm.split("の")[-1]
                if len(core) >= 2 and core in t:
                    return pickup("この行動のおともに（あなたのラッキーアイテム）", nm, "", q)
            return ""
        _done = [False]

        def _one(x):
            if _done[0]:
                return ""
            h = _act_pick(x)
            if h:
                _done[0] = True
            return h
        li = "\n    ".join(f'<li><span><b>{inline(x.get("title", ""))}</b>{inline(x.get("text", ""))}{_one(x)}</span></li>' for x in acts)
        a(f'<section class="fh-b27-sec" id="b27-action">\n  {h2(13, "action", "2027年の開運アクション")}\n  <ol class="fh-b27-acts">\n    {li}\n  </ol>\n</section>')
    else:
        a(f'<section class="fh-b27-sec" id="b27-action">\n  {h2(13, "action", "2027年の開運アクション")}\n  {miss_p()}\n</section>')

    # 14 お守りリスト
    am = yr.get("amulet") or {}
    om_start = len(H)
    a(f'<section class="fh-b27-sec" id="b27-omamori">\n  {h2(14, "omamori", "2027年のお守りリスト")}\n  <h3>2027年のラッキーカラー</h3>\n'
      f'  <p class="fh-b27-small">生まれ持ちのラッキーカラー（{esc(e["birthday_color"]["name"])}）とは別に、2027年の星と数から選んだ3色です。</p>')
    cols = am.get("colors") or []
    if cols:
        a('  <div class="fh-b27-rows">')
        for i, c in enumerate(cols):
            tag = ["メイン", "サブ", "アクセント"][i] if i < 3 else ""
            hx = (col_hex if c.get("name") == e["birthday_color"]["name"] and re.fullmatch(r"#[0-9A-Fa-f]{6}", col_hex or "") else None) or color_hex(c.get("name", ""), c.get("hex"))
            swh = f'<span class="fh-b27-sw" style="background:{esc(hx)}"></span>' if hx else '<span></span>'
            why = re.sub(r"^ラッキーカラー([。、のに])", r"生まれ持ちのラッキーカラー\1", c.get("why", ""))
            a(f'''    <div class="fh-b27-colrow fh-b27-colrow-np">
      {swh}<div class="fh-b27-who"><b>{esc(c.get("name", ""))}{f"（{tag}）" if tag else ""}</b><small>{inline(why)}</small></div>
    </div>''')
        a("  </div>")
        # ラッキーカラーの器は1枠だけ（メインの色。商品の色が合うときだけ）
        _c0 = cols[0]
        _hx0 = color_hex(_c0.get("name", ""), _c0.get("hex"))
        _cq, _ = color_pick(_c0.get("name", ""), _hx0)
        _pn = (GM.item("rakuten", _cq) or {}).get("name", "")
        if _cq.split(" ")[-1] in _pn and MUG_OK:
            PLAN["mug"] = {"color": _c0.get("name", ""), "q": _cq, "product": _pn[:60]}
            _mg = pickup(f"2027年のラッキーカラーの器（{_c0.get('name', '')}）", f"{fam_of(_c0.get('name', ''), _hx0)}系のマグカップ",
                         "" if LEAD.get("mug") else f"毎朝手に取る器を{_c0.get('name', '')}に近い色にすると、1年の色を暮らしに取り入れやすくなります。", _cq)
            if _mg:
                a("  " + lead_p(LEAD.get("mug")) + _mg)
    else:
        a("  " + miss_p())
    a("  <h3>ラッキーアイテム</h3>")
    items = am.get("items") or []
    if items:
        _ord = sorted(range(len(items)), key=lambda i: (0 if GM.photo(items[i].get("name", "")) else 1, i))
        _box = [] if SHOP_SLIM else [i for i in _ord if items[i].get("name") and not used(items[i]["name"])][:3]
        if _box:
            a('  <div class="fh-b27-shops">')
        PLAN["items"] = [items[i]["name"] for i in sorted(_box)]
        for i in sorted(_box):
            take(items[i]["name"])
            _ld = (LEAD.get("items") or {}).get(items[i]["name"])
            a("    " + (f'<div class="fh-b27-leadbox">{lead_p(_ld)}' if _ld else "") + shop_box(f"ラッキーアイテム {i + 1}", items[i].get("name", ""), "" if _ld else items[i].get("why", "")) + ("</div>" if _ld else ""))
        if _box:
            a("  </div>")
        _rest = [i for i in range(len(items)) if i not in _box]
        if _rest:
            a('  <ul class="fh-b27-restitems">' + "".join(f'<li><b>{esc(disp_name(items[i].get("name", "")))}</b>：{inline(items[i].get("why", ""))}</li>' for i in _rest) + "</ul>")
        if _ds_box and not SHOP_SLIM:  # 2026-10-22 守護石をお守りとして持つ人向け。あとのプレゼントの箱（3つまで）と体験ギフトの枠を残す
            a("  " + a8_line("hariqua", f"守護石の{e['birthday_stone']['name']}をお守りとして身につけるなら、パワーストーンの専門店で選ぶ方法もあります。", "Hariqua（ハリックァ）で天然石を見る", cap=11 - min(3, len(fx.get("present") or []))))
    else:
        a("  " + miss_p())
    num = am.get("number") or {}
    a("  <h3>ラッキーナンバー</h3>")
    if num.get("value") is not None:
        a(f'  <div class="fh-b27-nums"><span>{esc(num["value"])}</span></div>\n  <p class="fh-b27-small">{inline(num.get("why", ""))}</p>')
    else:
        a("  " + miss_p())
    stn = am.get("stone") or {}
    a(f'  <h3>守護石 {esc(stn.get("name", ""))}</h3>')
    a(f'  <p>{inline(stn["effect"])}</p>' if stn.get("effect") else "  " + miss_p())
    a("</section>")  # 守護石の商品は上の「誕生花・誕生石…」の守護石のカードにだけ出す（重複をなくす）

    # 15 誕生日プレゼント
    pres = fx.get("present") or []
    a(f'<section class="fh-b27-sec" id="b27-gift">\n  {h2(15, "gift", f"{md}生まれの人への誕生日プレゼント")}')
    if pres:
        _ord = sorted(range(len(pres)), key=lambda i: (0 if GM.photo(pres[i].get("item", "")) else 1, i))
        _box = [] if SHOP_SLIM else [i for i in _ord if pres[i].get("item") and not used(pres[i]["item"])][:3]
        if _box:
            a('  <div class="fh-b27-shops fh-b27-gifts">')
        PLAN["gifts"] = [pres[i]["item"] for i in sorted(_box)]
        for i in sorted(_box):
            take(pres[i]["item"])
            _ld = (LEAD.get("gifts") or {}).get(pres[i]["item"])
            a("    " + (f'<div class="fh-b27-leadbox">{lead_p(_ld)}' if _ld else "") + shop_box(f"プレゼント おすすめ {i + 1}", pres[i].get("item", ""), "" if _ld else pres[i].get("why", ""), "fh-b27-gift") + ("</div>" if _ld else ""))
        if _box:
            a("  </div>")
        _rest = [i for i in range(len(pres)) if i not in _box]
        if _rest:
            a('  <ul class="fh-b27-restitems">' + "".join(f'<li><b>{esc(disp_name(pres[i].get("item", "")))}</b>：{inline(pres[i].get("why", ""))}</li>' for i in _rest) + "</ul>")
        if not SHOP_SLIM:
            a("  " + a8_line("sowexp", "形の残る物より、一緒に過ごす時間を贈りたい相手には、体験ギフトという選び方もあります。", "ソウ・エクスペリエンスの体験ギフトを見る"))
        am_names = {x.get("name") for x in items}
        dup = [p.get("item") for p in pres if p.get("item") in am_names]
        if dup:
            warnings.append(f"{mmdd}: 誕生日プレゼントとお守りリストで同じ商品 {dup}")
    else:
        a("  " + miss_p())
    a("</section>")
    a("</div>")

    # 誕生日当日
    b = e["bday2027"]
    a(f'''<section class="fh-b27-today" id="b27-today">
  {h2(16, "cake", esc(ctx["bday_label"]) + "の運勢")}
  {paras(yr.get("bday"))}
  <p>{b["weekday"]}曜日・{esc(b["day_kanshi"])}の日。2027年のこの日の数は{b["personal_day"]}（{esc(b["pd_meaning"])}）。</p>
</section>''')

    # 16 生まれ年
    if slim:
        y_intro = "生まれ年を選ぶと表示されます（ページ全体に反映されます）。"
        y_tip = "生まれ年を選ぶと、ここに7つの占いの結果が出ます。"
        y_calc = f'生まれた時刻は正午として計算しています（<a href="{GUIDE}#year">くわしく</a>）。'
    else:
        y_intro = "ここから先の2つは、月日だけでは決まらない占いです。生まれ年を選ぶと表示されます（ここで選び直しても、ページ全体に反映されます）。"
        y_tip = "生まれ年を選ぶと、九星気学・干支・四柱推命・宿曜・マヤ暦・数秘・動物×色の結果がここに出ます。"
        y_calc = "生まれた時刻は正午として計算しています。節入りの日や立春の日に生まれた人は、時刻によって結果が変わることがあります。"
    a(f'''<section class="fh-b27-sec" id="b27-year">
  {h2(17, "year", "生まれ年でわかること")}
  <p>{y_intro}</p>
  <div class="fh-b27-panel" data-fh-panel>
    <div class="fh-b27-ypick"><label>{ic("year")}<span>生まれ年</span><select data-fh-year aria-label="生まれ年"></select></label><span class="fh-b27-ypick-note" data-fh-yearnote></span></div>
    <p class="fh-b27-paneltip" data-fh-noyear>{y_tip}</p>
    <div id="fh-b27-mine" hidden>
      <div class="fh-b27-res">
        <div>{ic("kyusei", "fh-b27-resic")}<small>九星気学の本命星</small><b id="fh-b27-star">—</b><span id="fh-b27-star-n"></span><a id="fh-b27-dir" href="/kaiun/compass/">この方角の意味を開運ライフで見る →</a><a id="fh-b27-star27" href="/kyusei/unsei-2027/">2027年の運勢を詳しく見る →</a></div>
        <div>{ic("eto", "fh-b27-resic")}<small>干支（生まれ年）</small><b id="fh-b27-eto">—</b><span id="fh-b27-eto-n"></span><a id="fh-b27-eto27" href="/unsei-2027/eto/">2027年の運勢を詳しく見る →</a></div>
        <div class="fh-b27-wide">{ic("shichu", "fh-b27-resic")}<small>四柱推命の命式（年柱・月柱・日柱）</small><b id="fh-b27-pillars">—</b><span id="fh-b27-nikkan-n"></span></div>
        <div>{ic("shuku", "fh-b27-resic")}<small>宿曜の本命宿</small><b id="fh-b27-shuku">—</b><span id="fh-b27-shuku-n"></span></div>
        <div>{ic("maya", "fh-b27-resic")}<small>マヤ暦（KIN）</small><b id="fh-b27-kin">—</b><span id="fh-b27-kin-n"></span><a id="fh-b27-kin27" href="/unsei-2027/maya/">2027年の運勢を詳しく見る →</a></div>
        <div>{ic("suhi", "fh-b27-resic")}<small>数秘のライフパス</small><b id="fh-b27-lp">—</b><span id="fh-b27-lp-n"></span></div>
        <div>{ic("animal", "fh-b27-resic")}<small>動物×色占い</small><b id="fh-b27-animal">—</b><span><a href="/animal-color/">60タイプの性格を見る →</a></span></div>
      </div>
      <p class="fh-b27-calcnote fh-b27-small">{y_calc}</p>
    </div>
  </div>
  <script>(function(){{var b=document.getElementById('fh-b27-star'),a=document.getElementById('fh-b27-star27');if(!b||!a)return;var S=['一白水星','二黒土星','三碧木星','四緑木星','五黄土星','六白金星','七赤金星','八白土星','九紫火星'];function u(){{var i=S.indexOf(b.textContent.trim());a.href='/kyusei/unsei-2027/'+(i>=0?'#ny-s'+(i+1):'');a.textContent=(i>=0?S[i]+'の':'')+'2027年の運勢を詳しく見る →';}}new MutationObserver(u).observe(b,{{childList:true,characterData:true,subtree:true}});var O={{childList:true,characterData:true,subtree:true}},SH='子丑寅卯辰巳午未申酉戌亥',AN=['ねずみ','うし','とら','うさぎ','たつ','へび','うま','ひつじ','さる','とり','いぬ','いのしし'],E=document.getElementById('fh-b27-eto'),EN=document.getElementById('fh-b27-eto-n'),EA=document.getElementById('fh-b27-eto27');function ue(){{if(!E||!EA)return;var t=E.textContent.trim(),m=(EN&&EN.textContent.match(/前年の「(..)」/)),k=m?m[1]:t.slice(0,2),i=SH.indexOf(k.charAt(1));EA.href='/unsei-2027/eto/'+(i>=0?'#et-'+i:'');EA.textContent=(i>=0?SH.charAt(i)+'年（'+AN[i]+'年）生まれの':'')+'2027年の運勢を詳しく見る →';}}if(E){{new MutationObserver(ue).observe(E,O);if(EN)new MutationObserver(ue).observe(EN,O);}}var SE=['赤い龍','白い風','青い夜','黄色い種','赤い蛇','白い世界の橋渡し','青い手','黄色い星','赤い月','白い犬','青い猿','黄色い人','赤い空歩く人','白い魔法使い','青い鷲','黄色い戦士','赤い地球','白い鏡','青い嵐','黄色い太陽'],KN=document.getElementById('fh-b27-kin-n'),KA=document.getElementById('fh-b27-kin27');function uk(){{if(!KN||!KA)return;var m=KN.textContent.match(/紋章「([^」]+)」/),i=m?SE.indexOf(m[1]):-1;KA.href='/unsei-2027/maya/'+(i>=0?'#mx-'+(i+1):'');KA.textContent=(i>=0?SE[i]+'の':'')+'2027年の運勢を詳しく見る →';}}if(KN)new MutationObserver(uk).observe(KN,O);}})();</script>
</section>''')

    # 17 バイオリズム＋日付を選んで見る「その日のひとこと」（改善第1弾 6）
    ypick = ('<div class="fh-b27-ypick"><label>' + ic("year") + '<span>生まれ年</span><select data-fh-year aria-label="生まれ年"></select></label>'
             '<span class="fh-b27-ypick-note" data-fh-yearnote></span></div>')
    if slim:
        b_intro = (f'<b>身体（23日）・感情（28日）・知性（33日）</b>の周期で、日ごとの体調の波を見る読み物です。<mark class="fh-b27-mk">大切な予定は「好調日」に。</mark>'
                   f'好調日・注意日の決め方は<a href="{GUIDE}#bio">説明ページ</a>へ。')
        b_legend = "凡例：★ 絶好調 ／ ◎ 好調 ／ 〇 普通 ／ △ 低調 ／ ▽ 注意（科学的な根拠のない読み物としてお楽しみください）"
        b_day = "日付を押すと、その日のひとことが出ます（ページの中で計算・送信しません）。"
    else:
        b_intro = ('バイオリズムは、<b>身体（23日）・感情（28日）・知性（33日）</b>の3つの周期で、体調や気分の波を見る考え方です。<mark class="fh-b27-mk">大切な予定は「好調日」に、「注意日」は無理をしない日に。</mark>'
                   '上の月別グラフが「月ごとの運勢」なのに対し、こちらは「日ごとの体調の波」です。')
        b_legend = ("凡例：★ 絶好調 ／ ◎ 好調 ／ 〇 普通 ／ △ 低調 ／ ▽ 注意。好調日＝3本の平均が0.6以上の日、注意日＝どれかの線が0を横切る日（切り替わりの日）。"
                    "バイオリズムは科学的な根拠が認められていない読み物として楽しんでください。")
        b_day = ("日付を押すと、その日の数（数秘）・日の干支・バイオリズムから「その日のひとこと」を出します（ページの中で計算。生年月日は送信・保存しません）。"
                 "生まれ年を選ばないときは、数秘と日の干支だけで読みます。")
    a(f'''<section class="fh-b27-sec" id="b27-bio">
  {h2(18, "bio", "2027年バイオリズムカレンダー")}
  <p>{b_intro}</p>
  {ypick}
  <div class="fh-b27-calbox" data-view="cal">
    <div class="fh-b27-mbtn" id="fh-b27-mbtn" role="group" aria-label="月を選ぶ"></div>
    <div class="fh-b27-view" role="group" aria-label="表示を切り替える"><button type="button" class="fh-b27-vbtn" data-fh-view="cal" aria-pressed="true">{ic("month")}カレンダー</button><button type="button" class="fh-b27-vbtn" data-fh-view="graph" aria-pressed="false">{ic("bio")}グラフ</button></div>
    <div class="fh-b27-cal" id="fh-b27-cal"></div>
    <div class="fh-b27-chart" id="fh-b27-bchart" hidden></div>
    <div class="fh-b27-bleg"><span class="fh-b27-bl-line"><i style="background:#d95926"></i>身体</span><span class="fh-b27-bl-line"><i style="background:#3987e5"></i>感情</span><span class="fh-b27-bl-line"><i style="background:#199e70"></i>知性</span><span><i class="fh-b27-band fh-b27-g"></i>好調日</span><span><i class="fh-b27-band fh-b27-c"></i>注意日</span></div>
    <div class="fh-b27-dayout" id="fh-b27-dayout" aria-live="polite"></div>
  </div>
  <div id="fh-b27-biowrap" hidden>
    <details class="fh-b27-table"><summary id="fh-b27-btitle">日ごとの表</summary><div id="fh-b27-btable"></div></details>
    <p class="fh-b27-small">{b_legend}</p>
    <div class="fh-b27-bio" id="fh-b27-bio"></div>
  </div>
  <p class="fh-b27-small">{b_day}</p>
</section>''')

    # 18 2028年に向けて
    a(f'''<section class="fh-b27-sec" id="b27-next">
  {h2(19, "next", "2028年に向けて")}
  {paras(yr.get("next_year"))}
</section>''')
    a(f'''<a class="fh-b27-promo" href="/seinengappi/">
  {ic("card", "fh-b27-promoic")}<small>生年月日を入れるだけ</small>
  <b>生年月日まるごと診断 →</b>
  <span>星座・九星・干支・四柱推命・宿曜・マヤ暦・数秘・動物×色をまとめて一枚のカードに。</span>
</a>''')
    a("<!--Ads3-->")  # WP QUADS の広告位置3：「あなたへ」の前
    a(f'''<section class="fh-b27-sec fh-b27-letter" id="b27-letter">
  <h2 class="fh-b27-hand">{ic("letter", "fh-b27-h2ic")}{md}生まれのあなたへ</h2>
  {paras(yr.get("to_you"))}
</section>''')

    # 19 あわせて読みたい
    pv, nx = e["prev"], e["next"]
    a(f'''<section class="fh-b27-sec" id="b27-links">
  {h2(20, "links", "あわせて読みたい")}
  <div class="fh-b27-lcards">
    {lcard(f"/{en}/", en, "el-" + e["element"], f"{SIGN_HIRA[sign]}の運勢", f"{sign_rng}生まれの性格と2027年")}
    {lcard("/compatibility/", "compat", "rose", "誕生日相性占い", "2人の誕生日で相性を見る")}
    {lcard("/kyusei/unsei-2027/", "kyusei", "lav", "2027年の運勢（九星気学）", "本命星別の総合運・月ごとの吉方位")}
    {lcard("/kaiun/compass/", "compass", "sage", "8方位の読み方", "開運ライフ｜本命星の吉方位に")}
    {lcard("/animal-color/", "animal", "yellow", "動物×色占い", "生年月日で60タイプ")}
    {lcard("/mbti/", "mbti", "blue", "MBTI占い", "性格タイプで見る2027年")}
    {lcard("/dream/", "dream", "lav", "夢解き図鑑", "気になる夢の意味を調べる")}
    {lcard(page_url(pv), "calendar-prev", "cream", f"{md_label(pv)}生まれ", "前の日の誕生日占い")}
    {lcard(page_url(nx), "calendar-next", "cream", f"{md_label(nx)}生まれ", "次の日の誕生日占い")}
  </div>
</section>''')

    # この占いについて（根拠の注記は1か所だけ）
    if slim:  # section と id="b27-about" は残す（ほかの場所からリンクされている）。根拠は説明ページへ
        a(f'''<section class="fh-b27-about" id="b27-about">
  <h3>この占いについて</h3>
  <p>{md}生まれの太陽は、{esc(sign)}の約{int(e["sun_deg_in_sign"])}度（1930〜2027年の平均）です。相性・月別スコア・◎○△・誕生石と誕生色・暦の決め方は、<a href="{GUIDE}">366日誕生日占いの読み方と計算のしかた</a>にまとめています。</p>
</section>''')
    else:
        a(f'''<section class="fh-b27-about" id="b27-about">
  <h3>この占いについて</h3>
  <ul>
    <li><b>星座と度数：</b>{md}生まれの太陽の位置は、1930〜2027年の各年の{md}正午（日本時間）の太陽の位置の平均で、{esc(sign)}の約{int(e["sun_deg_in_sign"])}度にあたります。星座の境目の日は、生まれた年と時刻で星座が変わることがあります。</li>
    <li><b>相性の選び方：</b>太陽の位置どうしが約120度・約60度・同じ星座の近い位置にある日を「相性の良い誕生日」、約90度・約180度の日を「気をつけたい誕生日」とし、誕生日の数のグループ（1・5・7＝行動派、2・4・8＝堅実派、3・6・9＝表現派）の組み合わせを加えて選んでいます。</li>
    <li><b>月別スコア：</b>西洋占星術（2027年の太陽・金星・火星・木星・土星）・数秘術（月の数）・暦の五行（月の干支）の3つを20〜100点にそろえて平均したものです。◎○△は366日×12か月の総合点の上位・下位4分の1で決めています。</li>
    <li><b>誕生日石・誕生色：</b>決まった公式の一覧はありませんが、多くのサイトや本で同じものが使われています。このサイトでは複数の一覧を突き合わせ、2つ以上で一致したものを載せています。</li><li><b>守護石・ラッキーカラー：</b>当サイト独自の選び方です。ラッキーカラーは日本の伝統色から七十二候や誕生花にちなんで、守護石はその月の誕生石・デーカンの星に対応する石・ラッキーカラーに近い石の中から、実際に販売されている石を選んでいます。</li>
    <li><b>誕生花：</b>日本花普及センターの「誕生花」一覧によります。</li>
    <li><b>暦：</b>二十四節気・七十二候・干支・九星・旧暦は、天文計算で求めた日時（日本時間）にもとづいています。</li>
  </ul>
</section>''')
    up = dt.date.fromisoformat(updated)
    a(f'<p class="fh-b27-foot">この記事は、西洋占星術・九星気学・干支・数秘術・七十二候・誕生花・誕生石・バイオリズムにもとづいて構成しています。月ごとの◎○△とグラフは計算で出したもので、占いの結果としてお読みください。<br>最終更新日：{up.year}年{up.month}月{up.day}日／<a href="/about/">この記事の作成方針について</a></p>')
    a("</div>\n</div>")

    body = "\n".join(H)
    pre = "../assets/" if sample else WP_ASSET
    v = "" if sample else f"?v={ASSET_VER}"
    head_assets = (f'<link rel="preconnect" href="https://fonts.googleapis.com">\n'
                   f'<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
                   f'<link href="{FONTS}" rel="stylesheet">\n'
                   f'<link rel="stylesheet" href="{pre}fh-b27.css{v}">\n'
                   '<style>figure.single_thumbnail{display:none}</style>')  # 2026-10-18 アイキャッチはOGP用（ページには出さない）
    tail_assets = (f'<script src="{pre}fh-b27-setsuiri.js{v}"></script>\n<script src="{pre}fh-b27-kyureki.js{v}"></script>\n'
                   f'<script src="{pre}fh-b27.js{v}"></script>')
    page = f'''<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{SITE}{page_url(mmdd)}">
<style>/* 確認用（WordPressでは不要） */body{{margin:0;background:#141824}}</style>
</head>
<body>
<!-- fh-b27:start  WordPress の本文に貼るのはここから（URL: {page_url(mmdd)}、親ページ 366uranai・スラッグ {mmdd[:2]}-{mmdd[2:]}） -->
<!--OffDef-->
{head_assets}
{body}
{tail_assets}
<!-- fh-b27:end -->
</body>
</html>
'''
    if SLOTS[0] > 12:
        warnings.append(f"{mmdd}: 商品枠が{SLOTS[0]}（12以下にする）")
    return page, warnings, {"title": title, "description": desc, "has_text": bool(T), "slots": SLOTS[0]}


def make_ctx(mats, text_dir):
    ycon = year_consts()
    know = knowledge()
    gen = {"center2027": ycon["center"], "monthStar2027": ycon["month_star"], "yearMin": YEAR_MIN, "yearMax": YEAR_MAX,
           "kyuseiKw": know["kyuseiKw"], "nikkan": know["nikkan"], "shukuKw": know["shukuKw"],
           "sealKw": know["sealKw"], "toneKw": know["toneKw"], "lpKw": know["lpKw"], "pdKw": know["pdKw"],
           # まるごと診断のタイプ解説（work/data/type_texts.json）。誕生日ページでは使わない
           "typeTexts": {k: v for k, v in json.load(open(os.path.join(DATA, "type_texts.json"), encoding="utf-8")).items() if not k.startswith("_")}}
    ctx = {"year": ycon, "know": know, "gen": gen, "order": sorted(mats), "stones": stones(),
           "kou_rng": ranges(mats, lambda x: x["kou"]),
           "dec_rng": ranges(mats, lambda x: (x["sign"], x["decan"])),
           "sign_rng": ranges(mats, lambda x: x["sign"]),
           "setsu_by_month": sekki_2027(), "stars": star_rows(), "texts": load_texts(text_dir)}
    return ctx


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mmdd", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--sample", action="store_true", help="work/out/sample/ に相対パスで出す")
    ap.add_argument("--text-dir", default=os.path.join(WORK, "text"))
    ap.add_argument("--updated", default=dt.date.today().isoformat())
    ap.add_argument("--shop-slim", action="store_true", help="商品枠を絞る（誕生石1つ＋Bizoux の1行だけ。2026-12-20 依頼C）")
    ap.add_argument("--guide-slim-all", action="store_true", help="366日すべて説明ページ方式（GUIDE_SLIM=None と同じ）")
    args = ap.parse_args()
    global SHOP_SLIM, GUIDE_SLIM
    if args.shop_slim:
        SHOP_SLIM = True
    if args.guide_slim_all:
        GUIDE_SLIM = None
    mats = json.load(open(os.path.join(DATA, "materials_366.json"), encoding="utf-8"))
    targets = sorted(mats) if args.all else args.mmdd
    if not targets:
        ap.error("MMDD を1つ以上指定するか --all をつけてください")
    bad = [t for t in targets if t not in mats]
    if bad:
        ap.error(f"不明な日付: {bad}")
    AFF_TPL.update(load_aff_templates())
    A8S.update(load_a8_shops())
    ctx = make_ctx(mats, args.text_dir)
    for _p in glob.glob(os.path.join(DATA, "ad_leads", "*.json")):
        LEADS[os.path.basename(_p)[:4]] = json.load(open(_p, encoding="utf-8"))
    plans = {}
    build_assets(ctx["gen"])
    odir = os.path.join(OUT, "sample" if args.sample else "html")
    os.makedirs(odir, exist_ok=True)
    allw, notext = [], []
    for k in targets:
        ctx_k = dict(ctx)
        b = mats[k]["bday2027"]["date"]
        ctx_k["bday_label"] = (f"2027年{int(b[5:7])}月{int(b[8:])}日（誕生日）" if b[5:] == f"{k[:2]}-{k[2:]}"
                               else f"2027年{int(b[5:7])}月{int(b[8:])}日（2月29日生まれの2027年の誕生日）")
        page, w, info = render(k, mats, ctx["texts"], ctx_k, sample=args.sample, updated=args.updated)
        plans[k] = dict(PLAN)
        allw += w
        if not info["has_text"]:
            notext.append(k)
        with open(os.path.join(odir, f"{k}.html"), "w", encoding="utf-8") as f:
            f.write(page)
    shops = sorted(set(AFF_COUNT) | set(AFF_SKIP) | set(AFF_TPL))
    links = "・".join(f"{SHOP_NAME.get(sh, sh)} {AFF_COUNT[sh]}か所" for sh in shops if AFF_COUNT[sh]) or "なし"
    skipped = "・".join(f"{SHOP_NAME.get(sh, sh)} {AFF_SKIP[sh]}個" for sh in shops if AFF_SKIP[sh]) or "なし"
    print(f"{len(targets)}ページ → {os.path.relpath(odir, WORK)}/  共通CSS/JS → out/assets/")
    print(f"アフィリエイト：{links}／ひな形が無いため出さなかったボタン：{skipped}")
    if args.all and not args.sample:  # 全ページのときだけ、ページ点検（check_pages.py）用に数を残す
        with open(os.path.join(WORK, "reports", "affiliate_count.json"), "w", encoding="utf-8") as f:
            json.dump({"pages": len(targets), "templates": sorted(AFF_TPL),
                       "links": {sh: AFF_COUNT[sh] for sh in shops},
                       "skipped_buttons": {sh: AFF_SKIP[sh] for sh in shops}}, f, ensure_ascii=False, indent=1)
    if args.all and not args.sample:
        json.dump(plans, open(os.path.join(OUT, "box_plan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    if notext:
        print(f"文章が未作成の日: {len(notext)}件（例: {', '.join(notext[:5])}）")
    for w in allw:
        print("警告:", w)


if __name__ == "__main__":
    main()
