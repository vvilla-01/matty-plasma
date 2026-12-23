"""Plain pixels of video, as both sides of the shared memory describe them. No Qt imports."""

PIXELS = 36_000_000  # 8K, as some phones record it.
# For each plane: bytes in one group, then how many pixels across and rows down it covers.
_LUMA, _WIDE = (1, 1, 1), (2, 1, 1)
PLANES = {
    "Format_YUV420P": (_LUMA, (1, 2, 2), (1, 2, 2)),
    "Format_YV12": (_LUMA, (1, 2, 2), (1, 2, 2)),
    "Format_YUV422P": (_LUMA, (1, 2, 1), (1, 2, 1)),
    "Format_YUV420P10": (_WIDE, (2, 2, 2), (2, 2, 2)),
    "Format_NV12": (_LUMA, (2, 2, 2)),
    "Format_NV21": (_LUMA, (2, 2, 2)),
    "Format_P010": (_WIDE, (4, 2, 2)),
    "Format_P016": (_WIDE, (4, 2, 2)),
    "Format_UYVY": ((4, 2, 1),),
    "Format_YUYV": ((4, 2, 1),),
    "Format_Y8": (_LUMA,),
    "Format_Y16": (_WIDE,),
    **{
        "Format_" + name: ((4, 1, 1),)
        for name in (
            *("ARGB8888", "ARGB8888_Premultiplied", "XRGB8888", "BGRA8888", "BGRA8888_Premultiplied"),
            *("BGRX8888", "ABGR8888", "XBGR8888", "RGBA8888", "RGBX8888", "AYUV", "AYUV_Premultiplied"),
        )
    },
}


def rows(name, width, height):
    """Packed length and number of rows for each plane."""
    if type(width) is not int or type(height) is not int:
        raise ValueError("Invalid video frame size")
    # Qt divides by the rows of color, of which a single row of pixels has none.
    if not (2 <= width <= 16384 and 2 <= height <= 16384 and width * height <= PIXELS):
        raise ValueError("Invalid video frame size")
    return [(size * -(-width // across), -(-height // down)) for size, across, down in PLANES[name]]


def pack(target, position, source, pitch, row, count):
    """Copy one plane without the padding after its rows. Returns the position behind it."""
    if pitch < row or (count - 1) * pitch + row > len(source):
        raise ValueError("Invalid video frame layout")
    if pitch == row:
        target[position : position + count * row] = source[: count * row]
        return position + count * row
    for y in range(count):
        target[position : position + row] = source[y * pitch : y * pitch + row]
        position += row
    return position


def unpack(target, pitch, source, position, row, count):
    """Copy one packed plane to rows that may have padding. Returns the position behind it."""
    end = position + count * row
    if pitch < row or end > len(source):
        raise ValueError("Invalid video frame layout")
    # Qt has no room for the last row of color of an odd height.
    room = (len(target) + pitch - row) // pitch
    if room < count - 1:
        raise ValueError("Invalid video frame layout")
    count = min(count, room)
    if pitch == row:
        target[: count * row] = source[position : position + count * row]
        return end
    for y in range(count):
        target[y * pitch : y * pitch + row] = source[position : position + row]
        position += row
    return end
