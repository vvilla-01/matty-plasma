import QtQuick

// Leads a remote or the arrow keys through a form by where its controls are. Their order
// alone would pass every day of a week on the way down.
Item {
    id: keys
    // Holds the controls. Beyond its ends the order leads on, to the buttons of the sheet.
    required property Item area
    // Where Down leads from the last of them, instead of where the order leads.
    property Item below: null
    // Nothing is above the first of them. The order would lead round to the last button of the sheet.
    property bool topmost: false
    // Nothing is beyond either end. Who asks knows where to go from there.
    property bool enclosed: false
    // The form's columns on either side, for one that has them.
    property FormKeys leftward: null
    property FormKeys rightward: null
    visible: false
    function controls(item, found=[]) {
        for (const child of item.children) {
            if (!child.visible || !child.enabled) continue
            // Tab can have one stop for many of them, such as a week. The arrows go through them all.
            if (child.activeFocusOnTab || child.arrows) found.push(child)
            else controls(child, found)
        }
        return found
    }
    function box(item) {
        const at = item.mapToItem(area, 0, 0)
        return {item: item, x: at.x + item.width/2, y: at.y + item.height/2, left: at.x, right: at.x + item.width, height: item.height}
    }
    function neighbour(from, key) {
        const here = box(from), all = controls(area).filter(x => x !== from).map(box)
        const beside = (a, b) => Math.abs(a.y - b.y) < Math.min(a.height, b.height)/2
        const near = (a, b) => Math.abs(a.x - here.x) - Math.abs(b.x - here.x)
        if (key === Qt.Key_Left || key === Qt.Key_Right) {
            const sign = key === Qt.Key_Right ? 1 : -1
            return all.filter(x => beside(x, here) && sign*(x.x - here.x) > 0).sort(near)[0]?.item ??
                   (sign > 0 ? rightward : leftward)?.level(from) ?? null
        }
        const sign = key === Qt.Key_Down ? 1 : -1
        const beyond = all.filter(x => !beside(x, here) && sign*(x.y - here.y) > 0)
                          .sort((a, b) => sign*(a.y - b.y))
        let row = beyond.filter(x => beside(x, beyond[0])).sort(near)
        // From a field as wide as the page to several things: with the first of them, and not with
        // whichever is below its middle.
        if (enclosed && row.length > 1 && row.every(x => x.left >= here.left - 1 && x.right <= here.right + 1))
            row = row.sort((a, b) => a.left - b.left)
        // The button that removes a row is at its side, and not on the way to the next.
        return (row.find(x => !x.item.aside) ?? row[0])?.item ?? (sign > 0 ? below : null) ??
               (enclosed || sign < 0 && topmost ? null : past(from, sign > 0))
    }
    // What is at the height of a control in another column, or nearest to one that is gone.
    function level(from) {
        // In one row not everything has its middle at the same pixel.
        const here = box(from), away = a => Math.abs(a.y - here.y) < 4 ? 0 : Math.abs(a.y - here.y)
        return controls(area).map(box)
            .sort((a, b) => away(a) - away(b) || Math.abs(a.x - here.x) - Math.abs(b.x - here.x))[0]?.item ?? null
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
            const to = neighbour(from, event.key)
            // On a page that fills the television, that page knows what is beyond.
            if (!to && enclosed) return
            to?.forceActiveFocus(Qt.TabFocusReason)
        } else return
        event.accepted = true
    }
}
