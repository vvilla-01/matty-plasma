import QtQuick
import QtQuick.Shapes

// KDE's own icon in a window. TV controls need a consistent stroke even when the icon theme changes
// from small symbolic icons to detailed, full-colour artwork at 32 px.
Loader {
    id: icon
    required property string glyph
    required property color ink
    property bool tv: client.bigscreen
    active: !!glyph
    readonly property bool solid: glyph==="media-playback-start" || glyph==="media-playback-pause" ||
                                  glyph==="like-liked" || glyph==="favorite-favorited" || glyph==="process-stop"
    readonly property string drawing: {
        if (!tv) return ""
        switch (glyph) {
        case "document-open-recent": return "M2.5 12 A9.5 9.5 0 1 1 21.5 12 A9.5 9.5 0 1 1 2.5 12 M12 6.5 V12 L16 14.5"
        case "folder": return "M2 6 Q2 4 4 4 H9 L12 7 H20 Q22 7 22 9 V18 Q22 20 20 20 H4 Q2 20 2 18 Z M2 10 H22"
        case "view-preview":
        case "image-gif":
        case "image-x-generic": return "M3 6 Q3 4 5 4 H19 Q21 4 21 6 V18 Q21 20 19 20 H5 Q3 20 3 18 Z M3 16 L9 10 14 15 17 12 21 16 M17 8 A1 1 0 1 1 15 8 A1 1 0 1 1 17 8"
        case "video-x-generic": return "M2 7 Q2 5 4 5 H14 Q16 5 16 7 V17 Q16 19 14 19 H4 Q2 19 2 17 Z M16 10 L22 6 V18 L16 14"
        case "go-home": return "M2 11 L12 2.5 22 11 M5 9 V21 H10 V14 H14 V21 H19 V9"
        case "mail-flag": return "M16 8 V14 Q16 17 19 16 C23 15 22 5 15 3 A9.5 9.5 0 1 0 16 21 M16 12 A4 4 0 1 1 8 12 A4 4 0 1 1 16 12"
        case "camera-photo": return "M2 9 Q2 7 4 7 H7 L9 4 H15 L17 7 H20 Q22 7 22 9 V18 Q22 20 20 20 H4 Q2 20 2 18 Z M16 13 A4 4 0 1 1 8 13 A4 4 0 1 1 16 13"
        case "edit-rename":
        case "document-edit": return "M3 21 L4 16 16.5 3.5 Q18 2 19.5 3.5 L20.5 4.5 Q22 6 20.5 7.5 L8 20 Z M14 6 L18 10"
        case "edit-copy": return "M10 8 H19 Q21 8 21 10 V19 Q21 21 19 21 H10 Q8 21 8 19 V10 Q8 8 10 8 Z M5 16 Q3 16 3 14 V5 Q3 3 5 3 H14 Q16 3 16 5"
        case "view-visible": return "M2 12 Q12 -1 22 12 Q12 25 2 12 Z M15 12 A3 3 0 1 1 9 12 A3 3 0 1 1 15 12"
        case "view-hidden": return "M2 12 Q12 -1 22 12 Q12 25 2 12 Z M15 12 A3 3 0 1 1 9 12 A3 3 0 1 1 15 12 M4 21 L20 3"
        case "transform-crop": return "M6 2 V16 Q6 18 8 18 H22 M18 22 V8 Q18 6 16 6 H2"
        case "plugins": return "M3 5 H8 A3 3 0 1 1 14 5 H19 V10 A3 3 0 1 1 19 16 V21 H14 A3 3 0 1 0 8 21 H3 V16 A3 3 0 1 0 3 10 Z"
        case "mail-attachment": return "M21.5 10.75 L12.5 19.75 A5.834 5.834 0 0 1 4.25 11.5 L12.5 3.25 A3.89 3.89 0 0 1 18 8.75 L9.75 17 A1.945 1.945 0 0 1 7 14.25 L14.5 6.75"
        case "input-gaming": return "M7 7 H17 C21 7 22 11 22 14 C22 17 21 18.5 19 18.5 C17.5 18.5 16.5 17 15.5 15.5 H8.5 C7.5 17 6.5 18.5 5 18.5 C3 18.5 2 17 2 14 C2 11 3 7 7 7 Z M7.5 9.5 V13 M5.75 11.25 H9.25 M15.5 10 h.1 M18 12.5 h.1"
        case "application-menu": return "M4 6.5 H20 M4 12 H20 M4 17.5 H20"
        case "application-exit": return "M12 3 V11.5 M7 6 A8 8 0 1 0 17 6"
        case "irc-channel-active": return "M9.5 3.5 L7 20.5 M17 3.5 L14.5 20.5 M4 8.5 H20.5 M3.5 15.5 H20"
        case "folder-new": return "M2 6 Q2 4 4 4 H9 L12 7 H20 Q22 7 22 9 V18 Q22 20 20 20 H4 Q2 20 2 18 Z M12 10.5 V16.5 M9 13.5 H15"
        case "view-grid": return "M4 4 H10 V10 H4 Z M14 4 H20 V10 H14 Z M4 14 H10 V20 H4 Z M14 14 H20 V20 H14 Z"
        case "folder-nature": return "M6 18.5 C1 10 8 4 20 4 C20 16 14 23 6 18.5 M3.5 21.5 C6 16 9.5 12.5 14 10"
        case "food": return "M5 3 V8 Q5 11 8 11 Q11 11 11 8 V3 M8 3 V21 M18 21 V3 C15 4.5 14 9 14.5 13.5 H18"
        case "games-config-options": return "M5 3 H19 Q21 3 21 5 V19 Q21 21 19 21 H5 Q3 21 3 19 V5 Q3 3 5 3 Z M8 8 h.1 M16 8 h.1 M12 12 h.1 M8 16 h.1 M16 16 h.1"
        case "applications-other": return "M9 18 C9 14.5 5.5 13.5 5.5 9 A6.5 6.5 0 0 1 18.5 9 C18.5 13.5 15 14.5 15 18 Z M10 21.5 H14"
        case "flag": return "M5 21 V3.5 C9 1.5 13 6 19 3.5 V13.5 C13 16 9 11.5 5 13.5"
        case "overflow-menu": return "M5 12 h.1 M12 12 h.1 M19 12 h.1"
        case "input-keyboard": return "M4 5 H20 Q22 5 22 7 V17 Q22 19 20 19 H4 Q2 19 2 17 V7 Q2 5 4 5 Z M6 9 h.1 M10 9 h.1 M14 9 h.1 M18 9 h.1 M6 12 h.1 M10 12 h.1 M14 12 h.1 M18 12 h.1 M8 15.5 H16"
        case "face-smile":
        case "smiley-add": return "M21.5 12 A9.5 9.5 0 1 1 2.5 12 A9.5 9.5 0 1 1 21.5 12 M8.7 9 v1 M15.3 9 v1 M8 14 Q12 19 16 14"
        case "mail-send": return "M2 10 L21.5 2.5 14 22 10 14 Z M10 14 L21 3"
        case "call-stop": return "M2 13 Q2 8 12 8 Q22 8 22 13 V16 Q22 17 21 17 L17 16 Q16 16 16 15 V13 Q12 11 8 13 V15 Q8 16 7 16 L3 17 Q2 17 2 16 Z"
        case "microphone-sensitivity-high":
        case "audio-input-microphone": return "M9 5 A3 3 0 0 1 15 5 V11 A3 3 0 0 1 9 11 Z M5 10 V11 A7 7 0 0 0 19 11 V10 M12 18 V22 M9 22 H15"
        case "microphone-sensitivity-muted": return "M9 5 A3 3 0 0 1 15 5 V10 M9 9 V11 A3 3 0 0 0 14 13.5 M5 10 V11 A7 7 0 0 0 16.5 16.5 M19 13 V10 M12 18 V22 M9 22 H15 M3 3 L21 21"
        case "document-import": return "M12 3 V14 M7 9.5 L12 14.5 17 9.5 M4 15 V19 Q4 21 6 21 H18 Q20 21 20 19 V15"
        case "document-export": return "M12 15 V3.5 M7 8 L12 3 17 8 M4 15 V19 Q4 21 6 21 H18 Q20 21 20 19 V15"
        case "document-open": return "M14 3.5 H20.5 V10 M20.5 3.5 L11 13 M9.5 5 H6 Q4 5 4 7 V18 Q4 20 6 20 H17 Q19 20 19 18 V14.5"
        case "document-save": return "M12 2.5 V15 M6.5 10 L12 15.5 17.5 10 M3 15 V19 Q3 21 5 21 H19 Q21 21 21 19 V15"
        case "document-share": return "M8.32 10.51 L15.68 6.49 M8.32 13.49 L15.68 17.51 M8.7 12 A3.1 3.1 0 1 1 2.5 12 A3.1 3.1 0 1 1 8.7 12 M21.5 5 A3 3 0 1 1 15.5 5 A3 3 0 1 1 21.5 5 M21.5 19 A3 3 0 1 1 15.5 19 A3 3 0 1 1 21.5 19"
        case "view-calendar":
        case "view-calendar-day": return "M5 5 H19 Q21 5 21 7 V19 Q21 21 19 21 H5 Q3 21 3 19 V7 Q3 5 5 5 Z M3 10 H21 M8 2 V7 M16 2 V7 M7 14 h1 M12 14 h1 M17 14 h.1 M7 17.5 h1 M12 17.5 h1"
        case "video-display": return "M5 4 H19 Q21 4 21 6 V15 Q21 17 19 17 H5 Q3 17 3 15 V6 Q3 4 5 4 Z M12 17 V21 M8 21 H16"
        case "audio-headphones": return "M3 16 V12 A9 9 0 0 1 21 12 V16 M3 14 Q3 12 5 12 H8 V21 H5 Q3 21 3 19 Z M21 14 Q21 12 19 12 H16 V21 H19 Q21 21 21 19 Z"
        case "view-list-details": return "M3 21 V10 H9 V21 Z M9 21 V4 H15 V21 Z M15 21 V14 H21 V21 Z"
        case "like":
        case "like-liked": return "M12 20.5 C9 18 2.5 13.5 2.5 8.7 C2.5 3.2 9 1.8 12 6.8 C15 1.8 21.5 3.2 21.5 8.7 C21.5 13.5 15 18 12 20.5 Z"
        case "media-playback-start": return "M6 4 Q6 2 8 3 L21 11 Q22.5 12 21 13 L8 21 Q6 22 6 20 Z"
        case "media-playback-pause": return "M5 4 H9 V20 H5 Z M15 4 H19 V20 H15 Z"
        case "music-note-16th": return "M9 18 V4 L20 2 V15.5 M9 9 L20 7 M9 18 A3 3 0 1 1 3 18 A3 3 0 1 1 9 18 M20 15.5 A3 3 0 1 1 14 15.5 A3 3 0 1 1 20 15.5"
        case "audio-volume-high": return "M3 9 H7 L12 5 V19 L7 15 H3 Z M16 8 Q20 12 16 16 M19 5 Q26 12 19 19"
        case "audio-volume-muted": return "M3 9 H7 L12 5 V19 L7 15 H3 Z M16 9 L22 15 M16 15 L22 9"
        case "view-refresh": return "M20 10 A8.2 8.2 0 1 0 19 17 M20 4 V10 H14"
        case "view-fullscreen": return "M3 9 V3 H9 M15 3 H21 V9 M21 15 V21 H15 M9 21 H3 V15"
        case "view-restore": return "M3 9 H9 V3 M15 3 V9 H21 M21 15 H15 V21 M9 21 V15 H3"
        case "window-minimize": return "M4 17 H20"
        case "process-stop": return "M7 5 H17 Q19 5 19 7 V17 Q19 19 17 19 H7 Q5 19 5 17 V7 Q5 5 7 5 Z"
        case "dialog-close":
        case "window-close": return "M5 5 L19 19 M5 19 L19 5"
        case "globe":
        case "internet-services":
        case "internet-web-browser": return "M21.5 12 A9.5 9.5 0 1 1 2.5 12 A9.5 9.5 0 1 1 21.5 12 M2.5 12 H21.5 M12 2.5 C6 6 6 18 12 21.5 C18 18 18 6 12 2.5 Z"
        case "object-locked":
        case "lock": return "M7 10 V7 A5 5 0 0 1 17 7 V10 M6 10 H18 Q20 10 20 12 V19 Q20 21 18 21 H6 Q4 21 4 19 V12 Q4 10 6 10 Z M12 14 V17"
        case "object-unlocked":
        case "unlock": return "M7 10 V7 A5 5 0 0 1 17 7 M6 10 H18 Q20 10 20 12 V19 Q20 21 18 21 H6 Q4 21 4 19 V12 Q4 10 6 10 Z M12 14 V17"
        case "configure": return "M3 7 H6 M12 7 H21 M3 17 H12 M18 17 H21 M12 7 A3 3 0 1 1 6 7 A3 3 0 1 1 12 7 M18 17 A3 3 0 1 1 12 17 A3 3 0 1 1 18 17"
        case "go-previous": return "M15.5 4 L7.5 12 15.5 20"
        case "arrow-right":
        case "go-next": return "M8.5 4 L16.5 12 8.5 20"
        case "arrow-down":
        case "go-down": return "M5 9 L12 16 19 9"
        case "go-up": return "M5 15 L12 8 19 15"
        case "list-add": return "M4 12 H20 M12 4 V20"
        case "list-remove": return "M4 12 H20"
        case "emblem-checked":
        case "emblem-ok-symbolic":
        case "dialog-ok":
        case "dialog-ok-apply":
        case "checkmark": return "M3 12 L9 18 21 5"
        case "zoom-in":
        case "zoom-out": return "M17 10 A7 7 0 1 1 3 10 A7 7 0 1 1 17 10 M15 15 L21 21 M7 10 H13" +
                                (glyph==="zoom-in" ? " M10 7 V13" : "")
        case "zoom-fit-best": return "M3 8 V3 H8 M16 3 H21 V8 M21 16 V21 H16 M8 21 H3 V16 M8 9 H16 V15 H8 Z"
        case "search": return "M17 10 A7 7 0 1 1 3 10 A7 7 0 1 1 17 10 M15 15 L21 21"
        case "insert-link": return "M9.5 14.5 L14.5 9.5 M10.5 7 L13.8 3.7 A4.6 4.6 0 0 1 20.3 10.2 L17 13.5 M13.5 17 L10.2 20.3 A4.6 4.6 0 0 1 3.7 13.8 L7 10.5"
        case "pin": return "M14 2 L22 10 M15 3 L8 8 L5 8 L4 9 L15 20 L16 19 V16 L21 9 M9.5 14.5 L3 21"
        case "documentinfo": return "M21.5 12 A9.5 9.5 0 1 1 2.5 12 A9.5 9.5 0 1 1 21.5 12 M12 7 V7.5 M12 11 V17"
        case "system-users":
        case "group": return "M12 8 A3.5 3.5 0 1 1 5 8 A3.5 3.5 0 1 1 12 8 M2 20 V19 C2 12.5 15 12.5 15 19 V20 M16 5 A3.5 3.5 0 0 1 16 11.5 M17.5 15 Q22 16 22 20"
        case "preferences-desktop-theme": return "M12 2 A10 10 0 1 1 12 22 A10 10 0 1 1 12 2 Z M12 2 V22 M16 7 V17 M19.5 10 V14"
        case "notifications":
        case "preferences-desktop-notification": return "M4 17 Q6 14 6 10 V9 A6 6 0 0 1 18 9 V10 Q18 14 20 17 Z M10 20 Q12 23 14 20"
        case "notifications-disabled": return "M4 17 Q6 14 6 10 V9 A6 6 0 0 1 18 9 V10 Q18 14 20 17 Z M10 20 Q12 23 14 20 M3 3 L21 21"
        case "draw-star":
        case "favorite":
        case "favorite-favorited": return "M12 2.8 L14.8 8.7 21.2 9.5 16.5 14 17.7 20.4 12 17.3 6.3 20.4 7.5 14 2.8 9.5 9.2 8.7 Z"
        case "wallet-open": return "M3 8 V6 Q3 4 5 4 H17 V8 M21 12 V8 H3 V18 Q3 20 5 20 H21 V16 M21 12 H16 A2 2 0 1 0 16 16 H21 Z"
        case "security-medium": return "M12 2 L20 5 V11 Q20 18 12 22 Q4 18 4 11 V5 Z M14 10 A2 2 0 1 1 10 10 A2 2 0 1 1 14 10 M12 12 V15"
        case "security-high": return "M12 2 L20 5 V11 Q20 18 12 22 Q4 18 4 11 V5 Z M8.5 11 L11 13.5 15.5 9"
        case "user-identity":
        case "user": return "M16 8 A4 4 0 1 1 8 8 A4 4 0 1 1 16 8 M4 21 C4 13.5 20 13.5 20 21"
        case "smartphone": return "M8 2.5 H16 Q18 2.5 18 4.5 V19.5 Q18 21.5 16 21.5 H8 Q6 21.5 6 19.5 V4.5 Q6 2.5 8 2.5 Z M11 18 H13"
        case "dialog-password": return "M11 12 A4.5 4.5 0 1 1 2 12 A4.5 4.5 0 1 1 11 12 M11 12 H22 V16 M17.5 12 V15"
        case "system-log-out": return "M14 4 H5 Q3 4 3 6 V18 Q3 20 5 20 H14 M9 12 H21 M17 8 L21 12 17 16"
        case "dialog-cancel":
        case "action-unavailable": return "M21.5 12 A9.5 9.5 0 1 1 2.5 12 A9.5 9.5 0 1 1 21.5 12 M5.5 5.5 L18.5 18.5"
        case "network-server": return "M5 3.5 H19 Q21 3.5 21 5.5 V9 Q21 11 19 11 H5 Q3 11 3 9 V5.5 Q3 3.5 5 3.5 Z M5 13 H19 Q21 13 21 15 V18.5 Q21 20.5 19 20.5 H5 Q3 20.5 3 18.5 V15 Q3 13 5 13 Z M7 7.25 h.1 M7 16.75 h.1 M11 7.25 H17 M11 16.75 H17"
        case "archive-insert": return "M4 4 H20 Q21 4 21 5 V9 H3 V5 Q3 4 4 4 Z M4.5 9 V18.5 Q4.5 20.5 6.5 20.5 H17.5 Q19.5 20.5 19.5 18.5 V9 M9.5 13.5 H14.5"
        case "edit-clear": return "M8 5 H19.5 Q21.5 5 21.5 7 V17 Q21.5 19 19.5 19 H8 L2 12 Z M11.5 9.5 L16.5 14.5 M16.5 9.5 L11.5 14.5"
        case "edit-delete": return "M4 6.5 H20 M9 6.5 V4.5 Q9 3 10.5 3 H13.5 Q15 3 15 4.5 V6.5 M6 6.5 L7 19 Q7.2 21 9 21 H15 Q16.8 21 17 19 L18 6.5 M10 11 V16.5 M14 11 V16.5"
        case "bookmarks": return "M6 5 Q6 3 8 3 H16 Q18 3 18 5 V21 L12 16 6 21 Z"
        case "draw-brush": return "M21 3 C16 5 11.5 9.5 10 13 L12 15 C15.5 13.5 19.5 8.5 21 3 Z M9 14.5 C6 14 5.5 16.5 5.5 18.5 C5.5 20 4.5 20.5 3 20.5 C6 22 11.5 21.5 11.5 16.5"
        case "format-text-bold": return "M7 4 H12.5 A4 4 0 0 1 12.5 12 H7 Z M7 12 H14 A4.25 4.25 0 0 1 14 20.5 H7 Z"
        case "view-sort-ascending": return "M3.5 6.5 H8 M3.5 12 H11 M3.5 17.5 H14 M18.5 5 V19 M15 15.5 L18.5 19 22 15.5"
        case "window-new": return "M12 20 H5 Q3 20 3 18 V6 Q3 4 5 4 H19 Q21 4 21 6 V11 M3 9 H21 M18 14 V21 M14.5 17.5 H21.5"
        case "system-software-update": return "M21.5 12 A9.5 9.5 0 1 1 2.5 12 A9.5 9.5 0 1 1 21.5 12 M12 7 V16.5 M8 12.5 L12 16.5 16 12.5"
        case "format-text-blockquote": return "M4 7 H9.5 V12 Q9.5 16.5 5 17.5 M14 7 H19.5 V12 Q19.5 16.5 15 17.5"
        case "mail-reply-sender": return "M9 5 L3 11 9 17 M3.5 11 H14 Q21 11 21 19"
        case "edit-undo": return "M8 4.5 L3.5 9 8 13.5 M4 9 H14.5 Q20.5 9 20.5 14.25 Q20.5 19.5 14.5 19.5 H9"
        case "mail-unread":
        case "mail-mark-unread":
        case "internet-mail": return "M5 5 H19 Q21 5 21 7 V17 Q21 19 19 19 H5 Q3 19 3 17 V7 Q3 5 5 5 Z M3.5 6.5 L12 13 20.5 6.5"
        case "view-conversation-balloon": return "M3 6 Q3 4 5 4 H19 Q21 4 21 6 V15 Q21 17 19 17 H10 L4 21 V17 Q3 17 3 15 Z"
        case "mail-message": return "M3 6 Q3 4 5 4 H19 Q21 4 21 6 V15 Q21 17 19 17 H10 L4 21 V17 Q3 17 3 15 Z M8 9 H16 M8 13 H13"
        default: return ""
        }
    }
    sourceComponent: drawing ? vector : themed
    Component {
        id: themed
        SystemIcon {
            glyph: icon.glyph
            color: icon.ink
        }
    }
    Component {
        id: vector
        Item {
            Shape {
                // Keep curves antialiased as TV controls scale, without MSAA
                // on the whole window. Qt's raster backend still uses QPainter.
                preferredRendererType: Shape.CurveRenderer
                antialiasing: true
                anchors.centerIn: parent
                width: 24
                height: 24
                scale: Math.min(parent.width, parent.height)/24
                ShapePath {
                    strokeColor: icon.ink
                    // Beside KDE's icons a thin one.
                    strokeWidth: icon.solid ? 1 : client.bigscreen ? 2 : 1.1
                    capStyle: ShapePath.RoundCap
                    joinStyle: ShapePath.RoundJoin
                    fillColor: icon.solid ? icon.ink : "transparent"
                    PathSvg { path: icon.drawing }
                }
            }
        }
    }
}
