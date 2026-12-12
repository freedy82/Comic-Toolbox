# Changelog

[繁體中文](change_log_zh.md) · [README](../README.md)

## v0.9.3 — In development

### Searcher and site profiles

- Added the Searcher tab before Downloader, with keyword search, automatic pagination, cancellation, site filtering, and result counts for each site and all sites combined.
- Added double-click and **Add to Downloader** actions to load a selected result's chapter or book list.
- Added search profiles for some sites.
- Added WEBTOON ORIGINALS and CANVAS search, MangaDex API search.
- Updated chapter extraction to read lists embedded behind the page's expand button.
- Added per-site delay and worker overrides.

### Downloader and verification

- Added JPG and PNG output options alongside **Keep unchanged**.
- Detected the actual downloaded image format and corrected mismatched extensions before saving or converting.
- Retried failed or unreadable images, then skipped files that still failed instead of canceling the entire download.
- Refreshed completion ticks after downloading while preserving checkbox selections.
- Added status-bar parsing progress for supported lists with multiple pages.
- Added optional ASCII comic folder names using pinyin, without random suffixes.
- Added an isolated PyQt6 verification browser with the main application icon and in-memory sessions. Verification opens when a site requests it.
- Normalized encoded search queries when matching verified pages and reused verified browser sessions for later HTML requests. A new challenge returns to the visible verification dialog.
- Hid the brief Node.js console window during chapter image-list decoding on Windows.

### Converter and AI tools

- Added Real-ESRGAN NCNN/Vulkan enhancement with four model choices, scale and tile settings, model-folder selection, and optional resizing to the original dimensions.
- Added a Real-ESRGAN model override in Converter and file-level logging without native tile-percentage output.
- Added Colorize settings and JPG/PNG conversion modes for DDColor, DDColor Artistic, DeOldify Artistic, and DeOldify Stable. Models can be downloaded and selected in the application.
- Enabled GPU colorization by default, added Windows DirectML support and CPU fallback, and reported the selected processing device in the conversion log.
- Improved DirectML handling for FP16 DeOldify models and made native backend errors readable in the application log.
- Preserved image dimensions during colorization and bypassed colorization for pages already detected as colored.
- Removed the DeOldify Video model from the comic colorization choices.

### Cropper and Archiver

- Enabled **Auto crop japanese comic (Simple Rules)** in two-page split mode. Landscape images are split into the right page (`.1`) and left page (`.2`); portrait and square images are left unsplit. Cover-mode rules remain separate.
- Updated manual crop window initialization and restored the full-height progress bar.
- Added CBR export and a manually selected `rar.exe` path in General settings, empty by default.
- Matched CBR entry names to CBZ naming instead of adding numeric prefixes.

### Reader and Translator

- Added an animated toolbar that appears at the top of the screen in full-screen mode and hides when the pointer leaves. It retains its normal opaque background and stays visible while toolbar menus or the chapter dropdown are open.
- Updated image fitting after entering full screen, and changed the full-screen icon to the restore icon while full screen is active.
- Made fit-height, fit-width, fit-both, and percentage-width choices mutually exclusive. Percentage choices retain a tick indicating the current selection.
- Improved continuous vertical page sizing and rendering for long pages.
- Added an autoplay progress-bar color setting below the reader background setting.
- Improved speech bubble detection, Google translation handling, and added MyMemory as an alternative translator.
- Added OTF font support, improved automatic text fitting, and restored more visible bubble backgrounds.
- Skipped invalid images in Reader, Converter, Cropper, Archiver, and Translator.

### Interface and packaging

- Migrated the application and verification browser to PyQt6, and updated dependencies for newer Python versions, including Python 3.14.
- Made the light theme the default, improved toolbar hover highlights and theme-aware links, and restored full-height progress bars.
- Adjusted minimum window sizing and expanded the Searcher site dropdown to use the available row width.
- Updated settings, worker shutdown, and window initialization to address application exits during settings changes, reading, cropping, and colorization.
- Made **File > Exit** quit the application directly rather than minimize it to the system tray.
- Added `make_exe.bat` for fresh PyInstaller builds, with supporting files and the browser helper grouped in `_internal` and unused bundled components excluded.
- Copied local `setting.ini`, `bookmarks.ini`, and `colorize_models` into the build folder when present.
- Added `make_zip.bat` for versioned Windows x64 packages, excluding those local settings, bookmarks, and colorization models.
- Added `uis/ui2py.bat` to regenerate Python UI files with PyQt6 and stored the restore-screen icon in the Qt resources.

## v0.9.1 (2022-09-10) — Happy Mid-Autumn Festival

- Added support for `dongmanmanhua.cn`.

## v0.9.0 (2022-05-08) — Happy Mother's Day

- Added a page-gap setting to Reader.
- Added language selection to Downloader.
- Added support for `mangadex.org` and `dmzj.com`.
- Updated the Reader interface.
- Added automatic re-paging for long Korean-style comic pages in Cropper.
- Added single-book downloads.
- Fixed Reader text that did not update after changing the interface language.
- Introduced Translator.

## v0.8.5 (2022-05-01)

- Added autoplay to Reader.
- Added indicators for downloaded chapters in Downloader.
- Added on-the-fly page rotation and a context menu to Reader.
- Updated rendering for Reader's three- and four-page modes.
- Cleaned up modules.

## v0.8.0 (2022-04-30)

- Introduced the comic reader.

## v0.7.0 (2022-04-24)

- Added the green theme.
- Fixed several issues and added full-screen mode to manual image cropping.
- Added rotation, horizontal flipping, and vertical flipping to batch image processing.
- Added [Real-CUGAN](https://github.com/nihui/realcugan-ncnn-vulkan) enhancement, particularly useful for older scans.
- Added support for `www.webtoons.com`.

## v0.6.5 (2022-04-23)

- Added DOCX export.
- Added the dark theme.
- Reorganized downloader code and dependencies.
- Added support for `www.dm5.com` and `readcomicsonline.ru`.

## v0.6.0 (2022-04-17)

- Added proxy support.

## v0.5.5 (2022-04-12)

- Added bookmarks.
- Expanded tooltips.

## v0.5.0 (2022-04-09)

- Initial release.
