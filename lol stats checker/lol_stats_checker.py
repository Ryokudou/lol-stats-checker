import tkinter as tk
from tkinter import messagebox
import requests
import json
import os
# Pillowのインポートを追加
try:
    from PIL import Image, ImageTk
except ImportError:
    # Pillowがない場合の代替処理（インストールを促す）
    messagebox.showerror("エラー", "Pillowライブラリが必要です。\n'pip install Pillow' を実行してください。")
    import sys
    sys.exit(1)


# --- 設定ファイルとAPI設定 ---
CONFIG_FILE = 'config.json'
# Riot Games APIの地域マッピング
REGION_MAP = {
    "NA (北米)": {"prefix": "na1", "match_region": "americas"},
    "EUW (西ヨーロッパ)": {"prefix": "euw1", "match_region": "europe"},
    "KR (韓国)": {"prefix": "kr", "match_region": "asia"},
    "JP (日本)": {"prefix": "jp1", "match_region": "asia"},
}

# 画像ファイルが存在するフォルダ名
IMAGE_FOLDER = "LOL rank icon"

# Riot APIのティア名と日本語ファイル名のマッピング (全角ファイル名に対応)
RANK_IMAGE_MAP = {
    "IRON": "IRON.png",
    "BRONZE": "BRONZE.png",
    "SILVER": "SILVER.png",
    "GOLD": "GOLD.png",
    "PLATINUM": "PLATINUM.png",
    "EMERALD": "EMERALD.png",
    "DIAMOND": "DIAMOND.png",
    "MASTER": "MASTER.png",
    "GRANDMASTER": "GRANDMASTER.png",
    "CHALLENGER": "CHALLENGER.png",
}

def load_config():
    """APIキーなどの設定をファイルから読み込む"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                return json.load(f)
        except (IOError, json.JSONDecodeError):
            return {}
    return {}

def save_config(config):
    """APIキーなどの設定をファイルに保存する"""
    try:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(config, f, indent=4)
        return True
    except IOError:
        return False

# --- Riot API サービス ---
class RiotApiService:
    def __init__(self, api_key):
        self.api_key = api_key
        self.headers = {"X-Riot-Token": self.api_key}

    def _make_request(self, prefix, url, params=None):
        """APIリクエストを実行するヘルパー関数"""
        # プレフィックスに応じてベースURLを正しく構築
        # prefixがjp1, na1などの場合: https://jp1.api.riotgames.com/lol...
        # prefixがasia, americasなどの場合: https://asia.api.riotgames.com/riot...
        if prefix in ["americas", "asia", "europe"]:
            # Match V5 APIなど、地域ベースのAPIはURLパスに /riot を使用
            base_url = f"https://{prefix}.api.riotgames.com/lol{url.replace('/match/v5', '/riot/match/v5')}"
        else:
            # Game V4 APIなど、プラットフォームベースのAPIはURLパスに /lol を使用
            base_url = f"https://{prefix}.api.riotgames.com/lol{url}"

        # URL構築の確認ログ（デバッグ用）
        # print(f"DEBUG: Requesting URL: {base_url}") 

        try:
            response = requests.get(base_url, headers=self.headers, params=params)
            response.raise_for_status() # HTTPエラー（4xx, 5xx）を捕捉
            return response.json()
        except requests.exceptions.HTTPError as e:
            # 403エラーが発生した場合、APIキーの問題として報告
            if response.status_code == 403:
                return {"error": "APIキーが無効、または期限切れです (403 Forbidden)"}
            elif response.status_code == 404:
                return {"error": "サモナー名またはデータが見つかりませんでした (404 Not Found)"}
            elif response.status_code == 429:
                return {"error": "レート制限を超過しました。しばらく待ってから再度試してください (429 Rate Limit)"}
            else:
                return {"error": f"HTTPエラーが発生しました: {e}"}
        except requests.exceptions.RequestException as e:
            return {"error": f"ネットワークエラーが発生しました: {e}"}
        except Exception as e:
            return {"error": f"予期せぬエラー: {e}"}

    def get_summoner_info(self, prefix, summoner_name):
        """サモナーIDとPUUIDを取得する"""
        return self._make_request(prefix, f"/summoner/v4/summoners/by-name/{summoner_name}")

    def get_league_entries(self, prefix, summoner_id):
        """ランク情報を取得する"""
        # ランク情報は通常、複数返される（SOLO/DUO, FLEXなど）
        return self._make_request(prefix, f"/league/v4/entries/by-summoner/{summoner_id}")

    def get_match_history_ids(self, match_region, puuid):
        """直近10試合の試合IDを取得する"""
        # /lol/match/v5は地域が異なる（americas, asia, europe）
        # count=10で直近10試合のみ取得
        # Riot APIの仕様に合わせてURLを /riot/match/v5/ に修正するために /lol を置き換え
        return self._make_request(match_region, f"/match/v5/matches/by-puuid/{puuid}/ids", params={"count": 10})

    def get_match_details(self, match_region, match_id):
        """試合の詳細（勝敗）を取得する"""
        # Riot APIの仕様に合わせてURLを /riot/match/v5/ に修正するために /lol を置き換え
        return self._make_request(match_region, f"/match/v5/matches/{match_id}")

# --- アプリケーションUIとロジック ---
class LoLStatsCheckerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LoL プレイヤー統計チェッカー")
        self.geometry("650x700") # 高さを調整
        self.config = load_config()
        self.api_key = self.config.get('api_key', '')
        # プレイヤー名を追加でロード
        self.last_summoner_name = self.config.get('last_summoner_name', '')
        self.riot_service = None
        self.image_cache = {} # ImageTkオブジェクトを保持
        
        self.load_rank_images() # 画像をロード
        self.create_widgets()
        self.update_api_key_display()

    def load_rank_images(self):
        """ランク画像を読み込み、キャッシュする"""
        for tier_key, filename in RANK_IMAGE_MAP.items():
            # ファイルパスを更新: IMAGE_FOLDER (LOL rank icon) をプレフィックスとして追加
            file_path = os.path.join(IMAGE_FOLDER, filename)
            
            if os.path.exists(file_path):
                try:
                    # 画像サイズを調整（例: 80x80）
                    original_image = Image.open(file_path)
                    resized_image = original_image.resize((80, 80)) 
                    # ImageTkオブジェクトをキャッシュに保存
                    self.image_cache[tier_key] = ImageTk.PhotoImage(resized_image)
                except Exception as e:
                    print(f"警告: 画像 '{file_path}' の読み込みまたはリサイズ中にエラーが発生しました: {e}")
                    self.image_cache[tier_key] = None
            else:
                print(f"警告: ランク画像ファイル '{file_path}' が見つかりません。")
                self.image_cache[tier_key] = None

    def toggle_key_visibility(self):
        """APIキー入力欄の表示/非表示を切り替える"""
        current_show = self.key_entry.cget('show')
        if current_show == '*':
            # 現在非表示（*）なので、表示（空文字）に切り替える
            self.key_entry.config(show='')
            self.toggle_button.config(text="非表示にする", bg="#ffc107", fg="black")
        else:
            # 現在表示（空文字）なので、非表示（*）に切り替える
            self.key_entry.config(show='*')
            self.toggle_button.config(text="表示する", bg="#17a2b8", fg="white")

    def create_widgets(self):
        """UIコンポーネントを作成し、配置する"""
        
        # フォント設定
        font_title = ('Arial', 14, 'bold')
        font_label = ('Arial', 10)
        font_result = ('Courier', 10, 'bold')

        # メインフレーム
        main_frame = tk.Frame(self, padx=15, pady=15)
        main_frame.pack(fill='both', expand=True)

        # 1. APIキー設定エリア
        key_frame = tk.LabelFrame(main_frame, text="1. APIキー設定 (一度保存すれば次回以降も使用されます)", font=font_title, padx=10, pady=10)
        key_frame.pack(fill='x', pady=10)

        # 入力とボタンを格納するサブフレーム
        input_button_frame = tk.Frame(key_frame)
        input_button_frame.pack(fill='x', padx=5, pady=5)

        tk.Label(input_button_frame, text="Riot Games APIキー:", font=font_label).pack(side='left', padx=5, pady=5)
        
        # APIキー入力欄
        self.key_entry = tk.Entry(input_button_frame, width=35, show='*') # show='*'で初期状態は非表示
        self.key_entry.insert(0, self.api_key)
        self.key_entry.pack(side='left', fill='x', expand=True, padx=5, pady=5)

        # 表示切り替えボタン
        self.toggle_button = tk.Button(input_button_frame, text="表示する", command=self.toggle_key_visibility, bg="#17a2b8", fg="white")
        self.toggle_button.pack(side='left', padx=(5, 10))
        
        # APIキー保存ボタン
        save_button = tk.Button(input_button_frame, text="APIキーを保存", command=self.save_api_key, bg='#28a745', fg='white')
        save_button.pack(side='left', padx=5)
        
        self.key_status_label = tk.Label(main_frame, text="", fg='blue')
        self.key_status_label.pack(fill='x', padx=5)


        # 2. 検索条件入力エリア
        search_frame = tk.LabelFrame(main_frame, text="2. プレイヤー情報検索", font=font_title, padx=10, pady=10)
        search_frame.pack(fill='x', pady=10)

        # 地域（サーバー）選択
        tk.Label(search_frame, text="地域 (サーバー):", font=font_label).grid(row=0, column=0, sticky='w', padx=5, pady=5)
        self.region_var = tk.StringVar(self)
        self.region_var.set("JP (日本)") # デフォルトを日本に設定
        region_options = list(REGION_MAP.keys())
        self.region_menu = tk.OptionMenu(search_frame, self.region_var, *region_options)
        self.region_menu.grid(row=0, column=1, sticky='ew', padx=5, pady=5)

        # サモナー名入力
        tk.Label(search_frame, text="サモナー名:", font=font_label).grid(row=1, column=0, sticky='w', padx=5, pady=5)
        self.summoner_entry = tk.Entry(search_frame, width=30)
        # 保存されたプレイヤー名を設定
        if self.last_summoner_name:
            self.summoner_entry.insert(0, self.last_summoner_name)
            
        self.summoner_entry.grid(row=1, column=1, sticky='ew', padx=5, pady=5)

        # 検索ボタン
        search_button = tk.Button(search_frame, text="情報検索", command=self.search_player_stats, bg='#007bff', fg='white', font=('Arial', 12, 'bold'))
        search_button.grid(row=2, column=0, columnspan=2, pady=10)
        
        search_frame.grid_columnconfigure(1, weight=1) # 入力フィールドを広げる

        # 3. 結果表示エリア
        result_frame = tk.LabelFrame(main_frame, text="3. 検索結果", font=font_title, padx=10, pady=10)
        result_frame.pack(fill='both', expand=True, pady=10)

        # ランク画像表示用のラベルを結果フレーム内に作成
        self.rank_image_label = tk.Label(result_frame, text="[ランク画像が表示されます]", font=('Arial', 10, 'italic'), fg='gray', width=12, height=5)
        self.rank_image_label.pack(pady=(5, 10))
        
        self.result_text = tk.Text(result_frame, wrap='word', height=15, width=70, font=font_result)
        self.result_text.pack(fill='both', expand=True)

    def update_api_key_display(self):
        """APIキーが設定されているかどうかに基づいてステータスを更新する"""
        if self.api_key:
            self.key_status_label.config(text="APIキーは正常に読み込まれています。", fg='green')
            self.riot_service = RiotApiService(self.api_key)
        else:
            self.key_status_label.config(text="APIキーが設定されていません。まずキーを保存してください。", fg='red')
            self.riot_service = None

    def save_api_key(self):
        """APIキーを読み取り、保存し、サービスを初期化する"""
        key = self.key_entry.get().strip()
        if not key:
            messagebox.showerror("エラー", "APIキーを入力してください。")
            return
            
        # config にAPIキーと最後のプレイヤー名を含める
        config = {'api_key': key, 'last_summoner_name': self.last_summoner_name}
        if save_config(config):
            self.api_key = key
            self.update_api_key_display()
            messagebox.showinfo("成功", "APIキーが保存されました。")
        else:
            messagebox.showerror("エラー", "APIキーの保存に失敗しました。ファイル書き込み権限を確認してください。")

    def display_result(self, text, is_error=False):
        """結果表示エリアにテキストを出力する"""
        self.result_text.delete(1.0, tk.END)
        self.result_text.insert(tk.END, text)
        self.result_text.tag_remove('error', 1.0, tk.END)
        if is_error:
            self.result_text.tag_add('error', 1.0, tk.END)
            self.result_text.tag_config('error', foreground='red')

    def search_player_stats(self):
        """プレイヤー情報を検索し、結果を表示するメインロジック"""
        if not self.riot_service:
            self.display_result("エラー: APIキーが設定されていません。先にAPIキーを保存してください。", is_error=True)
            self.rank_image_label.config(image='', text="[エラー]")
            return

        selected_region_name = self.region_var.get()
        region_config = REGION_MAP[selected_region_name]
        prefix = region_config["prefix"]
        match_region = region_config["match_region"]
        summoner_name = self.summoner_entry.get().strip()
        # champion_name は削除されたため、ここでは取得しません

        if not summoner_name:
            self.display_result("エラー: サモナー名を入力してください。", is_error=True)
            self.rank_image_label.config(image='', text="[未入力]")
            return

        # 検索前にプレイヤー名を設定ファイルに保存
        self.last_summoner_name = summoner_name
        current_config = load_config()
        current_config['last_summoner_name'] = self.last_summoner_name
        save_config(current_config)

        self.display_result(f"'{summoner_name}' ({selected_region_name}) の情報を検索中...")
        self.rank_image_label.config(image='', text="[検索中...]")

        # --- ステップ 1: サモナー情報の取得 ---
        summoner_info = self.riot_service.get_summoner_info(prefix, summoner_name)
        if "error" in summoner_info:
            self.display_result(f"サモナー情報取得エラー:\n{summoner_info['error']}", is_error=True)
            self.rank_image_label.config(image='', text="[エラー]")
            return

        summoner_id = summoner_info.get("id")
        puuid = summoner_info.get("puuid")
        
        output_lines = [
            f"--- プレイヤー情報 ({selected_region_name}) ---",
            f"サモナー名: {summoner_info.get('name')}",
            f"レベル: {summoner_info.get('summonerLevel')}",
            "\n"
        ]

        # --- ステップ 2: ランク情報の取得 ---
        league_entries = self.riot_service.get_league_entries(prefix, summoner_id)
        if "error" in league_entries:
            output_lines.append(f"ランク情報取得エラー:\n{league_entries['error']}")
            self.rank_image_label.config(image='', text="[ランク情報エラー]")
        else:
            # ソロ/デュオランクの情報を見つける
            solo_duo_rank = next((e for e in league_entries if e["queueType"] == "RANKED_SOLO_5x5"), None)
            
            output_lines.append("--- ランク情報 (ソロ/デュオ) ---")
            if solo_duo_rank:
                tier_key = solo_duo_rank.get('tier') # 例: "GOLD" (大文字)
                rank_image = self.image_cache.get(tier_key)
                
                # 画像表示のロジック
                if rank_image:
                    self.rank_image_label.config(image=rank_image, text="")
                    # ImageTkオブジェクトを保持するための参照をインスタンス変数に設定（GC防止）
                    self.rank_image_label.image = rank_image 
                else:
                    self.rank_image_label.config(image='', text=f"[{tier_key}画像が見つかりません]")

                # 結果テキストの準備
                # tier_keyは常に大文字なので、表示用に先頭だけ大文字にする
                display_tier = tier_key.capitalize()
                
                output_lines.append(f"ティア: {display_tier} {solo_duo_rank.get('rank')}")
                output_lines.append(f"LP: {solo_duo_rank.get('leaguePoints')}")
                wins = solo_duo_rank.get('wins', 0)
                losses = solo_duo_rank.get('losses', 0)
                total_games = wins + losses
                win_rate = f"{wins / total_games * 100:.1f}%" if total_games > 0 else "N/A"
                output_lines.append(f"勝利/敗北: {wins}勝 / {losses}敗")
                output_lines.append(f"勝率: {win_rate}")
            else:
                output_lines.append("ランク情報なし (Unranked)")
                self.rank_image_label.config(image='', text="[Unranked]") # Unrankedの場合はテキスト表示に
        
        output_lines.append("\n")


        # --- ステップ 3 & 4: 直近10戦の勝敗履歴の取得 ---
        output_lines.append("--- 直近10戦の勝敗履歴 ---")
        
        if not puuid:
            output_lines.append("試合履歴に必要なPUUIDが取得できませんでした。")
        else:
            match_ids_result = self.riot_service.get_match_history_ids(match_region, puuid)
            if "error" in match_ids_result:
                output_lines.append(f"試合ID取得エラー:\n{match_ids_result['error']}")
            else:
                match_ids = match_ids_result
                match_results = []
                # 直近10試合のIDを取得できたら、それぞれの詳細を取得
                for match_id in match_ids:
                    match_details = self.riot_service.get_match_details(match_region, match_id)
                    
                    if "error" in match_details:
                        match_results.append(f"[試合データ取得失敗: {match_details['error']}]")
                        continue

                    # 参加者リストから自分の情報を探す
                    player_participant = next((p for p in match_details.get("info", {}).get("participants", []) if p.get("puuid") == puuid), None)
                    
                    if player_participant:
                        game_type = match_details.get("info", {}).get("queueId", "???")
                        game_mode_name = self._get_queue_name(game_type)
                        
                        champion_played = player_participant.get("championName", "不明なチャンピオン")
                        win_status = "勝利 (WIN)" if player_participant.get("win", False) else "敗北 (LOSS)"
                        
                        match_results.append(f"[{win_status}] {champion_played} - {game_mode_name}")
                    else:
                        match_results.append("[プレイヤー情報が試合詳細に見つかりません]")

                if match_results:
                    for i, result in enumerate(match_results):
                        # 直近の試合から順に番号を振る
                        output_lines.append(f"  {i+1:02d}. {result}")
                else:
                    output_lines.append("直近10試合の履歴が見つかりませんでした。")

        self.display_result("\n".join(output_lines))

    def _get_queue_name(self, queue_id):
        """キューIDを分かりやすい名前に変換 (主要なもののみ)"""
        # 実際はより広範なキューIDリストが必要です
        if queue_id == 420:
            return "ランク ソロ/デュオ"
        elif queue_id == 440:
            return "ランク フレキシブル"
        elif queue_id == 400:
            return "ドラフトピック"
        elif queue_id == 430:
            return "ブラインドピック"
        elif queue_id == 450:
            return "ARAM"
        elif queue_id == 700:
            return "クラッシュ"
        else:
            return f"その他 ({queue_id})"

# --- アプリケーションの実行 ---
if __name__ == "__main__":
    # Tkinterのルートウィンドウを設定し、アプリケーションを開始
    app = LoLStatsCheckerApp()
    app.mainloop()
