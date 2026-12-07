"""Write an original block diagram with deliberately unspecified rail voltage."""

from argparse import ArgumentParser

from PIL import Image, ImageDraw, ImageFont


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", help="Output PNG path")
    args = parser.parse_args()
    image = Image.new("RGB", (550, 235), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=23)
    draw.rectangle((20, 60, 130, 140), outline="black", width=3)
    draw.text((36, 77), "VDD", fill="black", font=font)
    draw.rectangle((310, 45, 520, 168), outline="black", width=3)
    draw.text((337, 61), "U1  TMP117", fill="black", font=font)
    draw.text((335, 101), "V+", fill="black", font=font)
    draw.line((130, 103, 308, 103), fill="black", width=4)
    draw.polygon(((309, 103), (291, 95), (291, 111)), fill="black")
    image.save(args.output, format="PNG")


if __name__ == "__main__":
    main()
