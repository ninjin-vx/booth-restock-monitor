# BOOTH Restock Monitor / BOOTH 在庫監視ツール

v0.4.3 — 非公式・試作版 / Unofficial prototype

更新 / Update: 英語名を BOOTH Restock Monitor に変更（設定の保存先は互換性のため維持）。 / Renamed to BOOTH Restock Monitor; existing settings location retained for compatibility.

前回 / Previous:  `VOICEVOX:ずんだもん` の表示をタイトル直下に移動しました。 / Moved the voice credit directly below the title to keep it visible.

## 日本語

このツールは ChatGPT を使って作成しています。非公式の個人開発ツールです。

### 起動方法（Windows 10 / 11）
1. Python 3.10 以上をインストール（Tkinter を含む通常版）。
2. ZIP を展開して `Start.bat` をダブルクリック。
3. BOOTH 商品 URL を入力。初期値は FireBird A*。Discord Webhook は任意。
4. 30 / 45 / 60 秒または15分ごとから選択して「監視スタート」。初期設定は60秒。

### 商品ページ
- 「商品ページを開く」で既定ブラウザを開けます。
- 「在庫復活時に商品ページを自動で開く」は初期OFF。ONの場合、在庫ありへの変化につき1回だけ開きます（初回確認で在庫ありの場合も含む）。5秒ごとにタブを増やしません。設定は保存されます。
- ゲーム中でもブラウザの起動を試みますが、最前面表示やフォーカス移動はWindows・ゲーム・ブラウザの設定によって異なります。フルスクリーンで背面に開いた場合は Alt+Tab で切り替えてください。ゲームへのキー入力や強制フォーカス移動は行いません。自動購入はしません。

### ずんだもん音声
添付されたずんだもん（ノーマル）の3つのWAVを `assets` に同梱済みです。VOICEVOXのインストールや起動は不要です。電子アラームと音声を同じWAVに合成して再生します。音量スライダーは両方に適用され、在庫ありのループ中にも変更できます。

`Build_EXE.bat` を実行すると音声も含めてビルドします。EXE は `dist\BOOTHRestockMonitor.exe` に作成されます。ビルドにはネット接続（PyInstaller インストール）が必要です。

### 音声素材 / Voice Assets

VOICEVOX:ずんだもん

同梱されている音声ファイルの利用および再配布にあたっては、以下の利用規約を遵守してください。また、再配布先の利用者にも利用規約を遵守していただく必要があります。

Use and redistribution of the included voice files are subject to the following terms. You must also require any subsequent recipients to comply with these terms.

- VOICEVOX: https://voicevox.hiroshiba.jp/
- VOICEVOX 利用規約 / Terms of Use: https://voicevox.hiroshiba.jp/term/
- 音源利用規約 / Voice Asset Terms of Use: https://www.zunko.jp/con_ongen_kiyaku.html

### 監視仕様
- 1商品。日本語商品ページの購入ボタン・入荷通知ボタンから在庫を推定。複数種類の商品はどれか1つが購入可能なら在庫あり。種類指定なし。
- NICT公開NTP (`ntp.nict.jp`, UDP 123) と開始時・1時間ごとに同期。PC時計自体は変更しません。同期できない場合は監視失敗として30秒後に再試行します。
- 30秒: 00/30秒、45秒: 00→45→30→15→00秒（3分周期）、60秒: 毎分00秒。15分ごと: 毎時00・15・30・45分の00秒。時刻はJST、HTTPリクエスト送信の目標時刻です。サーバー到達時刻・在庫確保は保証しません。
- 初回から在庫がある場合にも通知します。在庫ありを検出すると5秒間隔（JSTの5秒刻み）に切り替え、電子アラームと「在庫が復活したのだ。」を約2.6秒周期でループ再生します。在庫切れを検出すると音を停止し、設定した通常監視間隔に戻します。監視停止・終了・監視失敗でもループを停止します（失敗時は専用音声を1回再生）。Discord通知は在庫ありに変化したときのみ送信します。通信の遅延時は無理に5秒間隔を維持せず、同時リクエストや遅れた監視の連打はしません。5秒監視は最大12回/分です。公開前にBOOTHの利用条件を確認してください。
- アクセス失敗（タイムアウト、DNS・接続エラー、HTTPエラー等）・判定不能・時刻同期失敗時は、失敗アラームと「監視に失敗したのだ。」を1回再生し、商品ページを自動で開きます（連続失敗中は最初の1回のみ、自動オープン設定とは独立）。30秒待って自動再試行し、成功後は通常のJSTスケジュールに復帰します。HTTP 429 は最低60秒、サーバー指定の Retry-After が長い場合はその時間を優先します。待機中も監視停止でキャンセルできます。Discord送信のみ失敗した場合は監視を継続します。
- 停止後は前の監視スレッドが終了次第、待機カウントなしで再開できます。再開後もJSTの予定時刻、手動再開時の送信間隔（最低5秒）、エラー時の待機期限を守ります。停止は以降のリクエストを停止しますが、すでに送信中の通信は取り消せません。
- 設定は `%LOCALAPPDATA%\BOOTHStockMonitor\settings.json` に保存します。Webhook は伏字表示ですが、設定ファイルには平文で保存されるため共有しないでください。
- 自動購入、ログイン、CAPTCHA回避、アクセス制限回避は行いません。BOOTHのガイドラインを遵守し、複数起動や過度のアクセスを避けてください。公式の入荷通知も併用してください。

### 在庫監視の仕組み（詳細）
1. 入力した商品URLを日本語版の `https://booth.pm/ja/items/<商品ID>` に統一します。
2. 監視開始時にNICT公開NTPサーバー (`ntp.nict.jp`, UDP 123) に問い合わせ、通信時間を考慮して時刻のずれを計算します。以降は補正済み時刻と単調増加時計を使い、監視中は約1時間ごとに再同期します。PCの時計設定は変更しません。
3. 次の監視予定時刻まで待機し、商品ページへHTTPS GETリクエストを1回送信します。ブラウザの自動操作やBOOTHのログイン情報・Cookieの読み取りは行いません。キャッシュの再検証を要求しますが、常に最新の情報が返る保証はありません。
4. 取得したHTMLを解析し、商品名と購入・入荷通知ボタンの状態を調べます。関連商品、説明欄、非表示要素などを可能な範囲で除外し、有効な「カートに入れる」があれば在庫あり、「入荷お知らせメールを受け取る」または「入荷お知らせメールを解除する」があれば在庫なしと判定します。単なる「在庫なし」表記だけでは判定しません。複数バリエーションのうち1つでも購入可能なら在庫ありです。認識できない場合は監視失敗として扱います。
5. 在庫ありに変化した場合（初回の確認で在庫ありだった場合も含む）、電子アラームとずんだもん音声のループ再生を開始し、設定に応じてDiscord通知と商品ページの自動表示を各1回行います。在庫ありの間は5秒刻みの監視へ切り替えます。在庫切れでアラームを停止し、通常間隔に戻ります。
6. 通信は順次実行し、前の在庫確認が終わる前に次の在庫確認を開始しません。遅れた時刻の分をまとめて送信することはありません。エラー時は上記の再試行処理を実行します。

| 通常監視モード | 送信予定時刻（JST）の例 | 通常時の目安 |
| --- | --- | --- |
| 30秒 | 21:00:00、21:00:30、21:01:00 | 120回/時 |
| 45秒 | 21:00:00、21:00:45、21:01:30、21:02:15 | 80回/時 |
| 60秒 | 21:00:00、21:01:00、21:02:00 | 60回/時 |
| 15分ごと | 21:00:00、21:15:00、21:30:00、21:45:00 | 4回/時 |

在庫ありの場合は、5秒刻み（最大12回/分を目安）に切り替わります。上記は送信予定時刻であり、通信やOSの処理、リダイレクトなどによって実際のアクセス数・タイミングは異なります。

### BOOTHの入荷お知らせメールについて
商品ページの「入荷お知らせメールを受け取る」「入荷お知らせメールを解除する」はどちらもそのままで大丈夫です。このツールを使うためにボタンを押したり、既存の通知設定を解除したりする必要はありません。BOOTH公式の入荷通知と併用できます。

### 免責事項・お願い
本ツールは在庫状況を確認し、通知するための非公式ツールです。商品の購入や在庫確保、通知の到達・正確性を保証するものではありません。購入はご自身で行ってください。利用は自己責任でお願いします。BOOTHの利用条件を遵守し、過度なアクセスや多重起動は避けてください。皆さんが無事に購入できることを願っています。

### 注意
Windows実機でのGUI、音声再生、NTP、Discord、実際のBOOTH HTML判定は未検証。HTML変更や一部の商品では検出に失敗する可能性があります。未知の表示は在庫ありと推測せず、監視失敗として再試行します。公開前に手動で在庫あり・なしの両方のページを検証してください。Pythonの構文、疑似HTML、スケジュール、音声生成データはローカルテスト対象です。

## English

This tool was created using ChatGPT. It is an unofficial personal project.

1. Install Python 3.10+ with Tkinter on Windows 10/11. Extract the ZIP and run `Start.bat`.
2. Enter a BOOTH item URL (FireBird A* is the default). Discord webhook is optional.
3. Select 30/45/60 seconds or 15 minutes and click Start monitoring. Default: 60 seconds.
4. Three Zundamon WAV files are bundled. No VOICEVOX installation is required. The electronic alarm and voice play together at a shared volume.
5. `Build_EXE.bat` installs PyInstaller and builds `dist\BOOTHRestockMonitor.exe` on Windows; an internet connection is required.

Use Open product page to launch the default browser. Optional automatic opening is OFF by default, persists in settings, and triggers once per transition to in stock (including the initial in-stock check), not on every 5-second check. Browser focus during games is not guaranteed. Use Alt+Tab if the browser opens behind a fullscreen game. The app does not simulate game input or force focus.

One item only. Any available variation triggers an alert; the initial in-stock check also triggers an alert. While stock is available, checks switch to 5-second JST slots and the combined alarm and stock voice loop (about 2.6 seconds per cycle). On confirmed stock depletion, the loop stops and the selected normal interval resumes. Stopping, closing, or a monitoring error ends the loop; a monitoring error plays its own one-shot alert. Discord is sent only on transition to available. Slow requests never overlap or cause catch-up bursts. Fast checks can reach 12 requests/minute; verify BOOTH usage rules before public release. 15-minute mode checks at :00, :15, :30 and :45 past each hour (zero seconds). Scheduled checks are aligned to JST via NICT NTP (UDP 123) on start and hourly. A failed synchronization, network request (timeout, DNS, connection, HTTP errors), or stock classification plays the one-shot failure alarm and Zundamon voice, and opens the product page once per consecutive failure episode, regardless of the optional restock auto-open setting. It retries automatically after 30 seconds, then returns to the JST schedule upon success. HTTP 429 waits at least 60 seconds; a longer server Retry-After takes precedence. Stop monitoring cancels pending retries. Discord failures alone do not stop monitoring. Restart is available as soon as the previous worker exits, without a UI cooldown. JST scheduling, minimum five-second request spacing on manual restart, and error retry deadlines still apply across stop/start. Stop prevents new requests but cannot undo one already in flight. Scheduled send times do not guarantee arrival times, availability, or successful purchases. No automatic purchasing or restriction bypass. Use responsibly and follow BOOTH guidelines; use the official restock notification too. The webhook secret is masked in the app but stored in plaintext in the local settings file; do not share it.

### How stock monitoring works
1. The item URL is normalized to the Japanese product page (`https://booth.pm/ja/items/<item ID>`).
2. On start, the app queries NICT's public NTP server (`ntp.nict.jp`, UDP 123), estimates the time offset using the network timestamps and tracks corrected time with a monotonic clock. It resynchronizes approximately hourly during monitoring. It does not change your PC's system clock.
3. At the next scheduled slot, the app sends an HTTPS GET request for the product page. It does not automate a browser, log into BOOTH, or read your browser cookies. It requests cache revalidation, but fresh content is not guaranteed.
4. The returned HTML is parsed for the product title and purchase/restock controls. The parser attempts to exclude recommendations, descriptions and hidden elements. An enabled Add to Cart control indicates availability; either the Japanese “Receive restock notification email” or “Cancel restock notification email” control indicates unavailability. Plain out-of-stock text alone is insufficient. Any available variation triggers an in-stock result. Unrecognized states are treated as monitoring failures.
5. On transition to in stock (including the initial check), the combined alarm and Zundamon voice loop begins. Discord notification and automatic browser opening each occur once if configured. Monitoring switches to 5-second slots while stock is detected; on confirmed depletion, the alarm stops and the normal interval resumes.
6. Stock checks run sequentially, without overlapping requests or catch-up bursts. Errors trigger the automatic retry procedure described above.

| Normal interval | Example scheduled send times (JST) | Nominal checks/hour |
| --- | --- | --- |
| 30 seconds | 21:00:00, 21:00:30, 21:01:00 | 120 |
| 45 seconds | 21:00:00, 21:00:45, 21:01:30, 21:02:15 | 80 |
| 60 seconds | 21:00:00, 21:01:00, 21:02:00 | 60 |
| 15 minutes | 21:00:00, 21:15:00, 21:30:00, 21:45:00 | 4 |

While in stock, the app targets 5-second slots (nominally up to 12 checks/minute). These are scheduled checks, not guaranteed request arrival times or exact HTTP request counts; network delays, OS scheduling and redirects can affect them.

### BOOTH's official restock notification
You can leave either the "Receive restock notification email" or "Cancel restock notification email" button on the product page as it is. There is no need to click it or disable an existing notification subscription to use this tool. You may use BOOTH's official restock notifications alongside it.

### Disclaimer
This is an unofficial tool for checking stock and sending alerts. It does not guarantee a successful purchase, stock reservation, or the accuracy or delivery of notifications. All purchase actions must be performed manually. Use at your own risk, follow BOOTH's terms, and avoid excessive requests or running multiple instances. Good luck getting your item!

Prototype limitations: Live Windows GUI/audio, real NTP/Discord and BOOTH HTML parsing have not been verified end to end. The parser may fail on some products or after website changes; unknown stock states trigger the failure and retry procedure rather than being reported as available. Test available and unavailable pages before distributing.

## Credits / Links
- VOICEVOX:ずんだもん — https://voicevox.hiroshiba.jp/ ; https://www.zunko.jp/con_ongen_kiyaku.html
- NICT public NTP — https://www.nict.go.jp/sts/ntp.html
- BOOTH guidelines — https://booth.pm/guidelines

Not affiliated with BOOTH, pixiv, NICT, VOICEVOX, or FireBird.
