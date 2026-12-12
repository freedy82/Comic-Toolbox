<img src="uis/resources/icon.png" align="right" width="100"/>

# Comic Toolbox (Manga Toolbox)

[繁體中文](readmes/README_zh.md)

Comic Toolbox is a desktop application for finding, downloading, reading, converting, cropping, archiving, and translating comics. It uses Python and PyQt6, with a light theme by default and optional dark and green themes.

This started as a personal project to learn Python and prepare comics for my Light 2 e-ink reader. I continue to improve it when time allows. Bug reports and suggestions are welcome through [GitHub Issues](https://github.com/freedy82/Comic-Toolbox/issues). If you find it useful, a star is appreciated!

## Features

- **Searcher:** search supported sites by keyword, collect additional result pages automatically, filter results by site, and send a selected title to Downloader. The site list shows the number of results from each site and the combined total.
- **Downloader:** download selected chapters, volumes, extras, or single books; manage bookmarks; choose whether to skip or overwrite existing files; and keep the original image format or convert to JPG or PNG.
- **Converter:** batch-convert images, adjust brightness, contrast, sharpness, and color, rotate or flip pages, enhance images with Real-CUGAN or Real-ESRGAN, and colorize grayscale pages with DeOldify or DDColor.
- **Cropper:** crop covers, split two-page spreads manually or automatically, and re-page long vertical comics.
- **Archiver:** create CBZ, CBR, EPUB, ZIP, PDF, or DOCX files, with options to combine chapters.
- **Reader:** open image folders with subfolders, CBZ, ZIP, and PDF files. Choose paged or continuous vertical reading, page order, single or multiple pages, fit modes, width percentages, rotation, bookmarks, autoplay, and full screen.
- **Translator:** detect and edit speech bubbles, recognize text with Tesseract, translate with Google or MyMemory, and export translated images. Custom TTF, TTC, and OTF fonts are supported; a font size of `0` fits the text automatically.
- **Settings:** configure download delays, parallel workers, proxies, image quality, ASCII comic folder names, reader background and autoplay progress colors, AI tools, and the RAR executable.

Unreadable images are skipped by the reader and image-processing tools. Downloads retry failed or unreadable images, then skip files that still fail so the remaining pages can continue.

## Site profiles

The following profiles include both Downloader and Searcher support:

| Site | Main domains | Search notes |
| --- | --- | --- |
| 8comic / ComicABC | `8comic.com`, `comicabc.com`, `comicbus.com` | Keyword search; chapter image decoding requires Node.js |
| DM5 | `dm5.com` | Comic title search |
| Dongman / 咚漫漫画 | `dongmanmanhua.cn` | Keyword search |
| MangaDex | `mangadex.org` | Title search through the MangaDex API |
| Manhuagui / 漫畫櫃 | `manhuagui.com`, `mhgui.com` | Comic title search |
| Read Comics Online | `readcomicsonline.ru` | Comic title search |
| WEBTOON | `webtoons.com` | Traditional Chinese ORIGINALS and CANVAS search |

Legacy profiles for Cartoonmad, DMZJ, Kumw5, and 2animx remain in the project and are marked unavailable in the application. Website changes, network restrictions, or verification requirements can affect individual profiles.

### Searching and downloading

1. Open **Searcher**, enter a keyword, and choose a site or **All supported sites**.
2. Click **Search**. Further result pages are collected automatically. Use the site dropdown to filter the collected results.
3. Select a result and click **Add to Downloader**, or double-click its row. This loads its chapter or book list so you can choose what to download.
4. In **Downloader**, choose **Skip** or **Overwrite**, then select an **Image format**: **Keep unchanged**, **JPG**, or **PNG**.
5. Select the chapters or books and click **Start Download**.

You can also paste a supported URL directly into Downloader. Completed items receive a tick after downloading, while your checkbox selections are retained. Parsing progress appears in the status bar for supported lists with multiple pages.

The downloader detects the image format from the downloaded content. **Keep unchanged** preserves that format and uses the matching extension, even when the website's URL has a different extension.

If a site requests human verification, complete it in the application's **Website verification** window, then click **Continue**. The verified browser session is kept in memory and reused when possible; another prompt appears if a new check is needed.

Please use reasonable download delays and worker counts in **Settings > Anti Ban**. Individual site profiles may override these settings.

Enable **Settings > General > ASCII comic folder names** when an external tool cannot handle CJK paths. Chinese characters are converted to pinyin, for example `咒术回战` becomes `zhou_shu_hui_zhan`. Characters without a supported reading use ASCII code labels.

## AI enhancement and colorization

### Real-CUGAN and Real-ESRGAN

Download the corresponding NCNN/Vulkan package and select its executable in **Settings > Real-CUGAN** or **Settings > Real-ESRGAN**. Keep the model files supplied with the package. These tools run separately from Comic Toolbox and require a compatible Vulkan GPU.

Real-ESRGAN settings include the models folder, model, scale, tile size, and an option to resize the enhanced image back to its original dimensions. Available models are:

- `realesrgan-x4plus` — the default general-purpose model.
- `realesrnet-x4plus` — general-purpose restoration with more conservative processing.
- `realesrgan-x4plus-anime` — a smaller model for anime and comic images.
- `realesr-animevideov3` — animation frames, with 2×, 3×, and 4× scales. The other models use 4×.

Use English (ASCII) folder and file names for Real-ESRGAN. Choose a Real-CUGAN or Real-ESRGAN mode in **Converter**; its model dropdown can override the saved Real-ESRGAN selection. Conversion logs show file-level progress rather than the engine's tile percentages.

### Colorize

1. Open **Settings > Colorize** and choose a models folder.
2. Select and download **DDColor**, **DDColor Artistic**, **DeOldify Artistic (FP16)**, or **DeOldify Stable (FP16)**, then save the settings.
3. In **Converter**, select a **Colorize** mode with JPG or PNG output. Use the saved model or choose another downloaded model from the dropdown.

GPU acceleration is enabled by default. The Windows x64 requirements use ONNX Runtime DirectML, with CPU fallback when GPU processing is unavailable. The conversion log reports the selected processing device.

Colorization preserves image dimensions. Pages detected as already colored bypass colorization and are copied or converted to the selected output format as needed. Models are downloaded separately and are not included in release ZIPs.

## Cropping and archiving

For **Converter**, **Cropper**, and **Archiver**, select the comic series folder before scanning its chapter or volume subfolders. For example:

```text
D:\comics\
└── Series name\
    ├── chapter-00001\
    │   ├── 001.jpg
    │   └── 002.jpg
    └── chapter-00002\
        └── 001.jpg
```

In **2 page split mode**, **Auto crop japanese comic (Simple Rules)** splits images whose width is greater than their height. The right half is saved as `filename.1.ext`, and the left half as `filename.2.ext`. Portrait and square pages are not split. Cover mode keeps its separate cropping rules.

CBR creation requires `rar.exe`. Select it in **Settings > General**; the path is empty by default. CBR entries use the same naming convention as CBZ entries. The built-in Reader supports folders, CBZ, ZIP, and PDF; CBR is an export format.

Use a separate output folder for conversions when you want to retain the original images. Review the source-removal option before cropping.

## Installation and Windows builds

For a Windows release, extract the complete application folder and launch `ComicToolbox.exe`. Keep the `_internal` folder beside it; it contains the required libraries, resources, and verification browser.

To run from source, use Python 3.11 or newer and install the project requirements:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start.py
```

Optional external tools are needed only for their respective features:

| Tool | Purpose |
| --- | --- |
| Node.js | Decode chapter image lists for 8comic / ComicABC |
| Tesseract and the required language data | OCR in Translator |
| Real-CUGAN or Real-ESRGAN NCNN/Vulkan | AI image enhancement |
| `rar.exe` | Create CBR archives |

The application uses PyQt6 only. AI colorization models are managed in **Settings > Colorize**. Translation text is sent to the selected online translation service.

Run `make_exe.bat` to install build dependencies and create a fresh PyInstaller build in `dist\ComicToolbox`. The script removes the previous application build, places supporting files and `ComicToolboxBrowser.exe` in `_internal`, and copies `setting.ini`, `bookmarks.ini`, and `colorize_models` from the project root when present.

Edit `VERSION` in `make_zip.bat`, then run it to create `dist\ComicToolbox_windows_x64.v<version>.zip`. Packaging excludes the application's root `setting.ini`, `bookmarks.ini`, and `colorize_models` folder. Keep the complete `_internal` folder in the distributed package.

After editing Qt Designer files, run `uis\ui2py.bat` to regenerate the Python UI files.

See the [external-tool installation guide](readmes/installation.md) and [changelog](readmes/change_log.md) for more information.

## Screenshots

These screenshots show earlier versions; the current interface includes additional tabs and settings.

### Searcher

![Searcher](readmes/screenshots/en/searcher_en.png)

### Downloader

![Downloader](readmes/screenshots/en/downloader_en.png)

### Reader

![Reader](readmes/screenshots/en/reader_en.png)

### Converter and image adjustments

![Converter](readmes/screenshots/en/converter_en.png)
![Image adjustments](readmes/screenshots/en/image_filter_en.png)

### Cropper

![Cropper](readmes/screenshots/en/cropper_en.png)
![Manual cropping](readmes/screenshots/en/image_cropper_en.png)

### Archiver

![Archiver](readmes/screenshots/en/archiver_en.png)

### Translator

Comic page credit: [Manga Library Z](https://www.mangaz.com/book/detail/44851).

![Translator](readmes/screenshots/en/translator_en.png)

### Settings, bookmarks, and themes

![Download delay settings](readmes/screenshots/en/settings_anti-ban_en.png)
![Bookmarks](readmes/screenshots/en/bookmarks_en.png)
![Dark theme](readmes/screenshots/en/dark_theme_en.png)

### Real-CUGAN example

2× enhancement with noise reduction: the original image is on the left, and the processed image is on the right.

![Real-CUGAN comparison](readmes/screenshots/real-cugan.jpg)

## Responsible use

This project is intended for personal learning and research. Please respect copyright and support creators and official releases. Do not redistribute downloaded or generated material or use this project for commercial activities.

## Acknowledgments

Parts of the downloader were inspired by:

- [ComicBook](https://github.com/lossme/ComicBook) by lossme.
- [ComicCrawler](https://github.com/eight04/ComicCrawler) by eight04.
- [manhuagui-dlr](https://github.com/HSSLC/manhuagui-dlr) by HSSLC.

Other references and resources:

- Speech bubble detection: [ComicVision](https://github.com/jemsbhai/comicvision/blob/master/Comic%20Vision.ipynb) by Muntaser Syed.
- AI enhancement: [Real-CUGAN](https://github.com/nihui/realcugan-ncnn-vulkan) and [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN).
- Python learning: Luo Hao's [Python — 100 Days](https://github.com/jackfrued/Python-100-Days).
- Original PyQt learning reference: [WongWong's PyQt tutorial series](https://www.wongwonggoods.com/category/portfolio/13th_ironman/). The application now uses PyQt6.
- Dark theme reference: [QSS-Skin-Builder](https://github.com/satchelwu/QSS-Skin-Builder).
- Some icons: [Icons8](https://icons8.com/icon/set/show/ios-glyphs).

## License

Comic Toolbox is licensed under the [GNU General Public License v3.0](LICENSE).
