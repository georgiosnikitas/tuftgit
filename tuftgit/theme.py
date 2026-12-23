# Catppuccin palettes exactly as defined in simulator/tuftgit.css.
PALETTES = {
    "macchiato": {
        "base": 0x24273A, "mantle": 0x1E2030, "crust": 0x181926, "surface": 0x363A4F, "overlay": 0x555B76,
        "text": 0xCAD3F5, "sub": 0xB8C0E0, "purple": 0xC6A0F6, "green": 0xA6DA95, "blue": 0x8AADF4,
        "peach": 0xF5A97F, "red": 0xED8796, "teal": 0x8BD5CA,
        "heat0": 0x363A4F, "heat1": 0x405849, "heat2": 0x537452, "heat3": 0x7AA775, "heat4": 0xA6DA95,
        "kbd": 0x181926,
    },
    "latte": {
        "base": 0xEFF1F5, "mantle": 0xE6E9EF, "crust": 0xDCE0E8, "surface": 0xCCD0DA, "overlay": 0x8C8FA1,
        "text": 0x363A52, "sub": 0x4C4F69, "purple": 0x752CC1, "green": 0x286621, "blue": 0x1748AC,
        "peach": 0x933900, "red": 0xA31943, "teal": 0x0C696C,
        "heat0": 0xDCE0E8, "heat1": 0xC4DFBC, "heat2": 0x92BF85, "heat3": 0x58924B, "heat4": 0x32752A,
        "kbd": 0xFFFFFF,
    },
}


def rgb(value):
    return (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF


def mix(a, b, amount):
    """CSS color-mix in srgb: `amount` of a over b (both 0xRRGGBB)."""
    ra, ga, ba = rgb(a)
    rb, gb, bb = rgb(b)
    return (round(ra * amount + rb * (1 - amount)) << 16) | (round(ga * amount + gb * (1 - amount)) << 8) | round(
        ba * amount + bb * (1 - amount))
