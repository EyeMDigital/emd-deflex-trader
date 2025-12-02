import os
import logging
import qrcode
from PIL import Image, ImageDraw


def add_rounded_corners(img: Image.Image, radius: int) -> Image.Image:
    """
    Adds rounded corners to the given PIL Image.

    Args:
        img (Image.Image): Source image.
        radius (int): Corner radius (in pixels).

    Returns:
        Image.Image: New image with rounded corners.
    """
    # Create a rounded mask
    circle = Image.new('L', (radius * 2, radius * 2), 0)
    draw = ImageDraw.Draw(circle)
    draw.ellipse((0, 0, radius * 2, radius * 2), fill=255)

    # Create an alpha layer for the image
    alpha = Image.new('L', img.size, 255)
    w, h = img.size

    # Paste corners
    alpha.paste(circle.crop((0, 0, radius, radius)), (0, 0))
    alpha.paste(circle.crop((0, radius, radius, radius * 2)), (0, h - radius))
    alpha.paste(circle.crop((radius, 0, radius * 2, radius)), (w - radius, 0))
    alpha.paste(circle.crop((radius, radius, radius * 2, radius * 2)), (w - radius, h - radius))

    # Apply rounded corners
    img.putalpha(alpha)
    return img


def generate_qr_code(data: str, output_file: str, logo_file: str, is_uri: bool = True):
    """
    Generates a QR code for either an Algorand URI or an arbitrary data string,
    embeds a logo in the center, applies rounded corners, and saves to file.

    Args:
        data (str): Either the Algorand address (if is_uri=True) or the raw payload.
        output_file (str): Path where the PNG will be saved.
        logo_file (str): Path to the logo image to embed.
        is_uri (bool): If True, prefixes data with "algorand://"; otherwise treats data as raw.
    """
    # Ensure the output directory exists
    os.makedirs(os.path.dirname(output_file), exist_ok=True)

    # Prepare the payload
    payload = f"algorand://{data}" if is_uri else data

    # Create the QR code
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4,
    )
    qr.add_data(payload)
    qr.make(fit=True)

    # Generate the QR image
    img = qr.make_image(fill_color="black", back_color="white").convert("RGBA")
    img = img.resize((256, 256), Image.LANCZOS)

    # Draw a white circle for the logo background
    draw = ImageDraw.Draw(img)
    center_x, center_y = img.size[0] // 2, img.size[1] // 2
    circle_radius = 46
    draw.ellipse(
        (center_x - circle_radius, center_y - circle_radius,
         center_x + circle_radius, center_y + circle_radius),
        fill=(255, 255, 255, 255)
    )

    # Embed the logo
    if os.path.exists(logo_file):
        logo = Image.open(logo_file).convert("RGBA")
        logo = logo.resize((90, 90), Image.LANCZOS)
        img.paste(logo, (center_x - 45, center_y - 45), logo)
    else:
        logging.warning(f"Logo file not found: {logo_file}")

    # Apply rounded corners and save the output
    img = add_rounded_corners(img, radius=20)
    img.save(output_file)
