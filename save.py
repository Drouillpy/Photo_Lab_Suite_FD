"""Save Image ICC Keeper: saves images to any folder on this computer.

Same naming, format and metadata options as the built-in Save Image node,
but the destination is an absolute folder instead of data/outputs. Images made
with Color Management Pro are saved in 16 or 32 bits when the format allows it.
"""
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from PIL import ImageCms

from color_models import display_image
from imaging import MAX_IMAGE_PIXELS, workflow_metadata
from media_files import embedded_workflow, next_image_path, publish_new, publishing_directory
from nodes import Node, NumberField
from nodes.save_image import FORMATS, NAMING_MODES, output_subfolder, settings
from studio_log import log

from .deep_files import depth_for, write
from .depth import profile_of


def destination(value):
    # Windows "Copy as path" adds quotes around the folder.
    value = str(value or "").strip().strip('"').strip()
    if not value:
        raise ValueError("Choose a destination folder with Browse, or type a full path.")
    folder = Path(value).expanduser()
    if not folder.is_absolute():
        raise ValueError(r"The destination must be a full path, for example E:\Images.")
    if folder.exists() and not folder.is_dir():
        raise ValueError(f"The destination is a file, not a folder: {folder}")
    return folder


def process(params, image, path=None, filename=None, subfolder=None):
    folder = destination(params.get("path", "") if path is None else path)
    folder = folder / output_subfolder(params, subfolder)
    if filename is None:
        filename = params.get("filename", "image")
    name, format_name, quality, naming = settings(params, filename)
    # Targeted previews check the settings but never write files, like Save Image.
    if publishing_directory() is not None:
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise ValueError("Output exceeds 40 megapixels.")
        saved = save(folder, image, name, format_name, quality, naming)
        log.info("Save Image ICC Keeper · %s bits · %s", depth_for(image, format_name), saved)
    return image


def save(folder, image, name, format_name, quality, naming):
    extension = FORMATS[format_name]
    if naming == "timestamp":
        name += "_" + datetime.now().strftime("%d_%m_%Y_%H-%M_%S")

    def candidate():
        if naming == "random":
            return folder / f"{name}-{uuid4().hex[:10]}{extension}"
        return next_image_path(folder, name, extension, naming == "increment")

    original, bits = image, depth_for(image, format_name)
    options = {"quality": quality}
    if image.mode != "CMYK" or format_name not in {"JPEG", "TIFF"}:
        image = display_image(image)
        if format_name == "JPEG" and image.mode not in {"RGB", "L", "CMYK"}:
            image = image.convert("RGB")
    workflow = embedded_workflow()
    if format_name == "WEBP" and image.mode == "L" and (gray := profile_of(image)):
        # WebP is always RGB, so a grayscale profile would not describe the file.
        screen = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
        image = ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(BytesIO(gray)), screen, outputMode="RGB")
        image.info["icc_profile"] = screen.tobytes()
    options["icc_profile"] = profile_of(image)
    metadata = workflow_metadata(workflow() if workflow else None, format_name)
    options.update(metadata)

    folder.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=folder, suffix=".tmp", delete=False) as temporary:
        pending = Path(temporary.name)
    try:
        if bits > 8:
            write(pending, original, format_name, bits, metadata)
        else:
            image.save(pending, format=format_name, **options)
        # Existing files are never replaced: a taken name moves to the next one.
        return publish_new(pending, candidate(), candidate)
    finally:
        pending.unlink(missing_ok=True)


# editor="directory" adds SpaghUI's native Browse button, which fills "path".
NODE = Node("Save Image ICC Keeper", "▣", "Entrées et sorties", process, terminal=True, editor="directory",
            description="Saves images to any folder on this computer, with their color profile and 16 or 32 bits when the format allows it.",
            ports=(("image", "Image"), ("path", "Folder"), ("filename", "Filename"), ("subfolder", "Subfolder")),
            port_types={"path": "text", "filename": "text", "subfolder": "text"},
            accepted_port_types={"path": ("text", "directory")},
            optional_ports=frozenset({"path", "filename", "subfolder"}),
            preserve_mode=True, preserve_color_model=True, fields={
                "path": {"kind": "text", "label": "Folder", "default": "", "maximumLength": 4096},
                "subfolder": {"kind": "text", "label": "Subfolder", "default": "", "maximumLength": 512},
                "prefix": {"kind": "text", "label": "Prefix", "default": "", "maximumLength": 80},
                "filename": {"kind": "text", "label": "Filename", "default": "image", "maximumLength": 80},
                "naming": {"kind": "select", "label": "Naming", "default": "increment", "options": NAMING_MODES},
                "format": {"kind": "select", "label": "Format", "default": "PNG",
                           "options": [[kind, "WebP" if kind == "WEBP" else kind] for kind in FORMATS]},
                "quality": NumberField("JPEG / WebP quality", 92, 1, 100),
            })
