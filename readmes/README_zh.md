<img src="../uis/resources/icon.png" align="right" width="100"/>

# Comic Toolbox 漫畫工具箱

[English](../README.md)

Comic Toolbox 是集合漫畫搜尋、下載、閱讀、轉檔、裁剪、封裝及翻譯功能的桌面工具，使用 Python 和 PyQt6 開發。預設採用淺色主題，也可切換為深色或綠色主題。

這個專案原本是我學習 Python 的練習，也用來整理適合 Light 2 電子墨水閱讀器的漫畫。有空時會繼續改進。如遇到問題或有建議，歡迎提交 [GitHub Issue](https://github.com/freedy82/Comic-Toolbox/issues)。如果覺得實用，也歡迎給專案一顆星！

## 主要功能

- **搜尋工具（Searcher）：** 以關鍵字搜尋支援的網站，自動讀取後續結果頁，按網站篩選結果，並將選定作品加入下載工具。網站下拉選單會顯示各站及全部結果的數量。
- **下載工具（Downloader）：** 批次下載章節、單行本、番外或單本作品，管理書籤，選擇略過或覆寫現有檔案，並保留原圖格式或轉為 JPG／PNG。
- **轉換工具（Converter）：** 批次轉檔，調整亮度、對比度、銳利度及色彩，旋轉或翻轉圖片，使用 Real-CUGAN／Real-ESRGAN 強化圖片，以及使用 DeOldify／DDColor 為灰階漫畫上色。
- **裁剪工具（Cropper）：** 裁剪封面、手動或自動分割雙頁圖片，以及將韓式長條漫畫重新分頁。
- **封裝工具（Archiver）：** 產生 CBZ、CBR、EPUB、ZIP、PDF 或 DOCX，並可合併多個章節。
- **閱讀器（Reader）：** 支援圖片資料夾及其子資料夾、CBZ、ZIP 和 PDF。可選擇分頁或垂直連續閱讀、閱讀方向、單頁或多頁、縮放模式、寬度百分比、旋轉、書籤、自動播放及全螢幕。
- **翻譯工具（Translator）：** 偵測及編輯對話框，以 Tesseract 進行 OCR，使用 Google 或 MyMemory 翻譯，並匯出翻譯後的圖片。支援自訂 TTF、TTC 和 OTF 字型；字型大小設為 `0` 時會自動配合文字框大小。
- **設定：** 可調整下載間隔、平行工作數、代理、圖片品質、ASCII 漫畫資料夾名稱、閱讀器背景及自動播放進度條顏色、AI 工具和 RAR 執行檔路徑。

閱讀器及圖片處理工具會略過無法讀取的圖片。下載失敗或圖片無法解碼時會先重試，超過重試次數後略過該檔案，繼續處理其餘頁面。

## 網站設定檔

以下網站已加入下載及搜尋設定檔：

| 網站 | 主要網域 | 搜尋說明 |
| --- | --- | --- |
| 8comic／無限動漫 | `8comic.com`、`comicabc.com`、`comicbus.com` | 關鍵字搜尋；解碼章節圖片清單需要 Node.js |
| DM5／動漫屋 | `dm5.com` | 漫畫名稱搜尋 |
| 咚漫漫畫 | `dongmanmanhua.cn` | 關鍵字搜尋 |
| MangaDex | `mangadex.org` | 透過 MangaDex API 搜尋作品名稱 |
| 漫畫櫃 | `manhuagui.com`、`mhgui.com` | 漫畫名稱搜尋 |
| Read Comics Online | `readcomicsonline.ru` | 漫畫名稱搜尋 |
| WEBTOON | `webtoons.com` | 繁體中文正式連載及 CANVAS 搜尋 |

專案仍保留動漫狂、動漫之家、酷漫屋和二次元動漫的舊設定檔，程式內已標示為不可用。個別網站的使用情況可能受版面變更、網路限制或驗證要求影響。

### 搜尋及下載

1. 開啟 **Searcher**，輸入關鍵字，再選擇單一網站或 **All supported sites（全部支援網站）**。
2. 按 **Search（搜尋）**。程式會自動讀取後續結果頁，可使用網站下拉選單篩選已收集的結果。
3. 選取作品後按 **Add to Downloader（加入下載工具）**，或連按結果兩下，載入章節或單行本清單，再選擇下載項目。
4. 在 **Downloader** 選擇略過或覆寫現有檔案，並設定 **Image format（圖片格式）** 為保留原格式、JPG 或 PNG。
5. 勾選需要的章節或單行本，按 **Start Download（開始下載）**。

也可直接在下載工具貼上支援的網址。下載完成後會更新項目的完成勾號，並保留原有勾選狀態。支援的多頁清單會在狀態列顯示解析進度。

下載工具會根據檔案內容辨識實際圖片格式。選擇保留原格式時，即使網址的副檔名不符，也會使用與實際格式相符的副檔名儲存。

如網站要求人機驗證，請在程式的 **Website verification（網站驗證）** 視窗完成驗證，再按 **Continue（繼續）**。已驗證的瀏覽器工作階段會保留在記憶體中，並在可行情況下重用；需要新驗證時才再次顯示視窗。

請在 **設定 > Anti Ban** 使用合理的下載間隔及工作數。個別網站設定檔可能覆寫這些設定。

如外部工具不支援中日韓文字路徑，可啟用 **設定 > General > ASCII comic folder names**。中文字會轉成拼音，例如 `咒术回战` 會變成 `zhou_shu_hui_zhan`；沒有對應讀音的文字則使用 ASCII 編碼標記。

## AI 圖片強化及上色

### Real-CUGAN 與 Real-ESRGAN

下載相應的 NCNN／Vulkan 套件，並在 **設定 > Real-CUGAN** 或 **設定 > Real-ESRGAN** 選擇執行檔。請保留套件內的模型檔。這些工具在獨立程序執行，需要相容的 Vulkan GPU。

Real-ESRGAN 可設定模型資料夾、模型、放大倍率、分塊大小，以及強化後是否縮回原始尺寸。目前可選模型如下：

- `realesrgan-x4plus`：預設的一般圖片模型。
- `realesrnet-x4plus`：較保守的一般圖片修復模型。
- `realesrgan-x4plus-anime`：適合動畫及漫畫圖片的較小模型。
- `realesr-animevideov3`：動畫影格模型，支援 2×、3× 和 4×；其餘模型使用 4×。

Real-ESRGAN 的資料夾及檔案名稱請使用英文（ASCII）字元。在 **Converter** 選擇 Real-CUGAN 或 Real-ESRGAN 模式；Real-ESRGAN 的模型下拉選單可覆寫已儲存的模型選項。轉換記錄顯示每個檔案的處理進度，不會列出引擎內部的分塊百分比。

### Colorize 上色

1. 在 **設定 > Colorize** 選擇模型資料夾。
2. 選擇並下載 **DDColor**、**DDColor Artistic**、**DeOldify Artistic（FP16）** 或 **DeOldify Stable（FP16）**，然後儲存設定。
3. 在 **Converter** 選擇輸出 JPG 或 PNG 的 **Colorize** 模式，使用設定中的模型，或從下拉選單選擇另一個已下載模型。

GPU 加速預設啟用。Windows x64 的相依套件使用 ONNX Runtime DirectML；GPU 無法處理時會改用 CPU。轉換記錄會顯示所選的處理裝置。

上色會保留圖片尺寸。偵測為已有色彩的頁面會略過上色，並按需要直接複製或轉成所選格式。模型需另外下載，不會包含在發行 ZIP 內。

## 裁剪及封裝

使用 **Converter**、**Cropper** 或 **Archiver** 時，請先選擇漫畫系列資料夾，再掃描其中的章節或單行本子資料夾。例如：

```text
D:\comics\
└── 作品名稱\
    ├── chapter-00001\
    │   ├── 001.jpg
    │   └── 002.jpg
    └── chapter-00002\
        └── 001.jpg
```

在 **2 page split mode（雙頁分割模式）** 使用 **Auto crop japanese comic (Simple Rules)**，會將寬度大於高度的圖片分成兩頁。右半頁儲存為 `filename.1.ext`，左半頁儲存為 `filename.2.ext`。直向及正方形圖片不會分割；封面模式仍使用其獨立裁剪規則。

建立 CBR 需要 `rar.exe`，請在 **設定 > General** 手動選擇，預設路徑為空。CBR 內的檔案採用與 CBZ 相同的命名方式。內建閱讀器支援資料夾、CBZ、ZIP 和 PDF；CBR 是匯出格式。

如需保留原圖，轉換時請使用另一個輸出資料夾。裁剪前也請留意是否啟用了刪除來源圖片的選項。

## 安裝與 Windows 打包

使用 Windows 發行版時，請解壓縮完整程式資料夾，再執行 `ComicToolbox.exe`。旁邊的 `_internal` 資料夾包含必要程式庫、資源及驗證瀏覽器，請一併保留。

從原始碼執行需要 Python 3.11 或更新版本，並安裝專案相依套件：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start.py
```

以下外部工具只在使用相應功能時需要：

| 工具 | 用途 |
| --- | --- |
| Node.js | 解碼 8comic／無限動漫的章節圖片清單 |
| Tesseract 及所需語言資料 | 翻譯工具的 OCR |
| Real-CUGAN／Real-ESRGAN NCNN／Vulkan | AI 圖片強化 |
| `rar.exe` | 建立 CBR 封裝檔 |

程式只使用 PyQt6。AI 上色模型在 **設定 > Colorize** 管理。翻譯文字會傳送至所選的線上翻譯服務。

執行 `make_exe.bat` 會安裝打包相依套件，以 PyInstaller 重新建立 `dist\ComicToolbox`。腳本會清除上一次的程式建置，將相依檔案及 `ComicToolboxBrowser.exe` 放入 `_internal`，並在專案根目錄存在 `setting.ini`、`bookmarks.ini` 和 `colorize_models` 時複製到程式資料夾。

先修改 `make_zip.bat` 的 `VERSION`，再執行腳本，即可產生 `dist\ComicToolbox_windows_x64.v<version>.zip`。打包時會排除程式根目錄的 `setting.ini`、`bookmarks.ini` 及 `colorize_models` 資料夾；發行套件需保留完整的 `_internal`。

修改 Qt Designer 介面檔後，可執行 `uis\ui2py.bat` 重新產生 Python 介面檔。

更多資訊請參閱[外部工具安裝說明](installation_zh.md)及[版本更新](change_log_zh.md)。

## 介面截圖

以下截圖來自較早版本；目前介面已增加其他分頁及設定。

### 搜尋器

![搜尋器](screenshots/zh/searcher_zh.png)

### 下載工具

![下載工具](screenshots/zh/downloader_zh.png)

### 閱讀器

![閱讀器](screenshots/zh/reader_zh.png)

### 轉換及圖片調整

![轉換工具](screenshots/zh/converter_zh.png)
![圖片調整](screenshots/zh/image_filter_zh.png)

### 裁剪工具

![裁剪工具](screenshots/zh/cropper_zh.png)
![手動裁剪](screenshots/zh/image_cropper_zh.png)

### 封裝工具

![封裝工具](screenshots/zh/archiver_zh.png)

### 翻譯工具

漫畫頁面來自 [Manga Library Z](https://www.mangaz.com/book/detail/44851)。

![翻譯工具](screenshots/zh/translator_zh.png)

### 設定、書籤及主題

![下載間隔設定](screenshots/zh/settings_anti-ban_zh.png)
![書籤](screenshots/zh/bookmarks_zh.png)
![深色主題](screenshots/zh/dark_theme_zh.png)

### Real-CUGAN 效果

2 倍放大及降噪效果：左方為原圖，右方為處理後圖片。

![Real-CUGAN 效果比較](screenshots/real-cugan.jpg)

## 使用須知

本專案用於個人學習及研究。請尊重版權，支持創作者及正版作品。請勿散布下載或產生的內容，也請勿將本專案用於商業活動。

## 鳴謝與參考

下載工具部分參考了以下專案：

- lossme 的 [ComicBook](https://github.com/lossme/ComicBook)。
- eight04 的 [ComicCrawler](https://github.com/eight04/ComicCrawler)。
- HSSLC 的 [manhuagui-dlr](https://github.com/HSSLC/manhuagui-dlr)。

其他參考及資源：

- 對話框偵測：Muntaser Syed 的 [ComicVision](https://github.com/jemsbhai/comicvision/blob/master/Comic%20Vision.ipynb)。
- AI 強化：[Real-CUGAN](https://github.com/nihui/realcugan-ncnn-vulkan) 與 [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN)。
- Python 學習：駱昊的 [Python — 100 天從新手到大師](https://github.com/jackfrued/Python-100-Days)。
- 最初的 PyQt 學習參考：[嗡嗡的 PyQt 教學系列](https://www.wongwonggoods.com/category/portfolio/13th_ironman/)。程式目前已使用 PyQt6。
- 深色主題參考：[QSS-Skin-Builder](https://github.com/satchelwu/QSS-Skin-Builder)。
- 部分圖示：[Icons8](https://icons8.com/icon/set/show/ios-glyphs)。

## 許可證

Comic Toolbox 漫畫工具箱採用 [GNU General Public License v3.0](../LICENSE)。
