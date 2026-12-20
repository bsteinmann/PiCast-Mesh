-- PiCast ticker: scrolls one line of text along the bottom edge as an ASS overlay.
--
-- Usage from picastd (over mpv IPC):
--   script-message picast-ticker "Text to scroll"     show / replace the text
--   script-message picast-ticker ""                   hide the ticker
--
-- Status: skeleton, not yet verified on hardware (milestone M1). The text width is an
-- estimate; TODO(M1): measure it exactly and check smoothness on a Raspberry Pi 3.

local mp = require("mp")

local RES_X, RES_Y = 1920, 1080
local FONT_SIZE = 48
local SPEED = 140 -- overlay pixels per second
local FRAME = 1 / 30

local overlay = mp.create_osd_overlay("ass-events")
overlay.res_x = RES_X
overlay.res_y = RES_Y

local text = ""
local x = RES_X
local last = nil
local timer = nil

local function escape(s)
    s = s:gsub("[\r\n]+", " ")
    s = s:gsub("\\", "\\\\")
    s = s:gsub("{", "\\{")
    s = s:gsub("}", "\\}")
    return s
end

local function estimated_width()
    return #text * FONT_SIZE * 0.5
end

local function render()
    overlay.data = string.format(
        "{\\an1\\pos(%d,%d)\\fs%d\\bord2\\1c&HFFFFFF&\\3c&H000000&}%s",
        math.floor(x), RES_Y - 24, FONT_SIZE, escape(text)
    )
    overlay:update()
end

local function tick()
    local now = mp.get_time()
    local dt = last and (now - last) or FRAME
    last = now
    x = x - SPEED * dt
    if x < -estimated_width() then
        x = RES_X
    end
    render()
end

local function set_text(new_text)
    text = new_text or ""
    if text == "" then
        if timer then timer:kill() end
        overlay:remove()
        return
    end
    x = RES_X
    last = nil
    if not timer then
        timer = mp.add_periodic_timer(FRAME, tick)
    else
        timer:resume()
    end
end

mp.register_script_message("picast-ticker", set_text)
