import QtQuick

// Size each pair independently. At a shared height H the two previews
// consume H*(aspect1 + aspect2) plus one gap, even after a late decode.
Column {
    id: strip
    required property var files
    required property bool inView
    signal openRequested(int position)
    signal saveRequested(var file)
    signal gifStateChanged()
    // One for the full size. The rows and their tiles shrink, the gaps do not.
    property real shrink: 1
    property real fullHeight: 0
    readonly property real gaps: Math.max(0, pairs.count-1)*spacing
    function measure() {
        let sum = 0
        for (let i=0; i<pairs.count; ++i) sum += pairs.itemAt(i)?.fullHeight ?? 0
        fullHeight = sum
    }
    spacing: 6*ui.scale

    function itemAt(index) {
        const pair = pairs.itemAt(Math.floor(index/2))
        return index%2 ? pair?.rightTile : pair?.leftTile
    }

    Repeater {
        id: pairs
        model: Math.ceil(strip.files.length/2)
        onItemAdded: strip.measure()
        onItemRemoved: strip.measure()
        Row {
            id: pair
            required property int index
            property GalleryTile leftTile
            property GalleryTile rightTile
            spacing: 8*ui.scale
            readonly property real available: strip.width - (rightTile ? spacing : 0)
            readonly property real combined: (leftTile?.aspect || 0) + (rightTile?.aspect || 0)
            readonly property real fullHeight: combined ?
                Math.max(1, Math.min(300*ui.scale, available / combined)) : 1
            readonly property real frameHeight: Math.max(1, fullHeight*strip.shrink)
            onFullHeightChanged: strip.measure()

            Repeater {
                // A reaction, avatar update or history refresh can replace
                // the row object while all its attachment IDs stay the same.
                // Keep both delegates and their textures in that case.
                model: Math.min(2, Math.max(0, strip.files.length - 2*pair.index))
                onItemAdded: (slot, tile) => {
                    if (slot === 0) pair.leftTile = tile
                    else pair.rightTile = tile
                }
                onItemRemoved: (slot, tile) => {
                    if (slot === 0) pair.leftTile = null
                    else pair.rightTile = null
                }
                GalleryTile {
                    required property int index
                    file: strip.files[2*pair.index + index] || ({})
                    inView: strip.inView
                    height: pair.frameHeight
                    width: Math.max(1, pair.frameHeight*aspect)
                    onGifReadyChanged: strip.gifStateChanged()
                    onOpenRequested: strip.openRequested(2*pair.index + index)
                    onSaveRequested: strip.saveRequested(file)
                }
            }
        }
    }
}
