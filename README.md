# Photo Lab Suite FD for SpaghUI

Photo tools for [SpaghUI](https://github.com/orion4d/SpaghUI).

| Node | Purpose |
|---|---|
| **Color Management Pro** | A complete color workflow in one node, with a live preview |
| **Save Image ICC Keeper** | Saves to any folder and keeps the color profile and bit depth |

## Color Management Pro

![Color Management Pro](docs/screenshot.png)

1. **Convert Color**: RGB or grayscale, 8, 16 or 32 bits per channel
2. **Assign Profile**: attach an ICC profile without changing the pixels
3. **Convert to Profile**: four rendering intents and black point compensation
4. **Exposure**: exposure, offset and gamma
5. **Curves**: smooth curves, blend modes, opacity and their own presets
6. **Color Balance**: shadows, midtones and highlights
7. **Hue/Saturation**: master, six color ranges and colorize

Each section can be folded or turned off. Settings can be saved as presets.

## Save Image ICC Keeper

Saves to any folder on your computer and keeps what Color Management Pro prepared:

| Format | Bits per channel | Color profile |
|---|---|---|
| PNG | 8 or 16 | yes |
| TIFF | 8, 16 or 32 | yes |
| JPEG, WebP | 8 | yes |

## Install

In SpaghUI, open **Manager**, install the pack, enable it and restart. Until it is listed in the community registry, paste `https://github.com/Drouillpy/Photo_Lab_Suite_FD` in the Manager, with the pack ID `photo_lab_suite_fd`.

Requires SpaghUI 0.1.8 or later. No extra Python package is needed. Color conversions use Little CMS, which comes with SpaghUI, so Photoshop is not required.

## Presets and profiles

| Preset | Mode | Bits | Final profile |
|---|---|---|---|
| **RVB SDR** | RGB | 8 | sRGB |
| **RVB HDR** | RGB | 16 | eciRGB v2 compatible |
| **B&W SDR** | Grayscale, saved as RGB | 8 | sRGB |
| **B&W HDR** | Grayscale, saved as RGB | 16 | eciRGB v2 compatible |

RVB is French for RGB. HDR here means more bits and a wider color space, not an HDR display format.

The profile folder contains sRGB L\*, sRGB L\*-D50, sGray L\*, sGray with the sRGB tone curve and an eciRGB v2 compatible profile. They were computed for this pack from published primaries and contain no third-party file. sRGB, sGray and profiles compatible with Adobe RGB (1998), Display P3 and ProPhoto RGB are also built in, and profiles installed on the system are listed too.

Your files are kept outside the pack, so updates never touch them:

- Presets: `data/photo_lab_suite_fd/presets/`
- Your ICC profiles (`.icc`, `.icm`): `data/photo_lab_suite_fd/presets/Color_Profile/`

## Good to know

- Generated images have no profile. Assign sRGB first, then convert to another profile.
- Place Color Management Pro last, just before saving. Other nodes can drop the profile or the extra bit depth.
- Use **Save Image ICC Keeper** for the final file. SpaghUI's own Save Image writes 8 bits per channel, and its JPEG and WebP files do not keep the profile.

## Français

**Color Management Pro** réunit en un seul nœud toute la gestion de la couleur : profondeur 8, 16 ou 32 bits, profils ICC, exposition, courbes, balance des couleurs et teinte/saturation, avec aperçu en direct. **Save Image ICC Keeper** enregistre dans le dossier de votre choix en gardant le profil et le 16 bits. Attribuez d'abord un profil (sRGB pour une image générée), puis convertissez. Vos préréglages et vos profils sont dans `data/photo_lab_suite_fd/` et ne sont pas touchés par les mises à jour.

## License

MIT. Parts are adapted from SpaghUI, copyright Orion4D.
Not affiliated with Adobe or the European Color Initiative. Adobe, Photoshop and Adobe RGB are trademarks of Adobe.
