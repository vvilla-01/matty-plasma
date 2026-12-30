import QtQuick

// Leads a remote or the arrow keys through a form by where its controls are. Their order
// alone would pass every day of a week on the way down.
Item {
    id: keys
    // Holds the controls. Beyond its ends the order leads on, to the buttons of the sheet.
    required property Item area
    visible: false
    function controls(item, found=[]) {
        for (const child of item.children) {
            if (!child.visible || !child.enabled) continue
            if (child.activeFocusOnTab) found.push(child)
            else controls(child, found)
        }
        return found
    }
    function box(item) {
        const at = item.mapToItem(area, 0, 0)
        return {item: item, x: at.x + item.width/2, y: at.y + item.height/2, height: item.height}
    }
    function neighbour(from, key) {
        const here = box(from), all = controls(area).filter(x => x !== from).map(box)
        const beside = (a, b) => Math.abs(a.y - b.y) < Math.min(a.height, b.height)/2
        const near = (a, b) => Math.abs(a.x - here.x) - Math.abs(b.x - here.x)
        if (key === Qt.Key_Left || key === Qt.Key_Right) {
            const sign = key === Qt.Key_Right ? 1 : -1
            return all.filter(x => beside(x, here) && sign*(x.x - here.x) > 0).sort(near)[0]?.item ?? null
        }
        const sign = key === Qt.Key_Down ? 1 : -1
        const beyond = all.filter(x => !beside(x, here) && sign*(x.y - here.y) > 0)
                          .sort((a, b) => sign*(a.y - b.y))
        const row = beyond.filter(x => beside(x, beyond[0])).sort(near)
        // The button that removes a row is at its side, and not on the way to the next.
        return (row.find(x => !x.item.aside) ?? row[0])?.item ?? past(from, sign > 0)
    }
    function past(from, forward) {
        for (let next = from.nextItemInFocusChain(forward); next && next !== from; next = next.nextItemInFocusChain(forward)) {
            let part = next
            while (part && part !== area) part = part.parent
            if (!part) return next
        }
        return null
    }
    function take(event) {
        const from = ui.activeFocusItem
        if (!from) return
        if (event.key === Qt.Key_Select && from.click) {
            if (!event.isAutoRepeat) from.click()
        } else if ([Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right].includes(event.key)) {
            neighbour(from, event.key)?.forceActiveFocus(Qt.TabFocusReason)
        } else return
        event.accepted = true
    }
}
