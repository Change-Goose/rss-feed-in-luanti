-- RSS-Feed in Luanti: Mod-folder storage with world-aware chat delivery
local modpath = minetest.get_modpath(minetest.get_current_modname())
local worldpath = minetest.get_worldpath()

local main_script = modpath .. "/main.py"
local venv_python_unix = modpath .. "/.venv/bin/python"
local venv_python_win = modpath .. "/.venv/Scripts/python.exe"

local config_file = modpath .. "/config.json"
local feed_file = modpath .. "/feed.json"
local queue_file = modpath .. "/queue.json"
local scanner_log = modpath .. "/scanner.log"

local check_timer = 0
local CHECK_INTERVAL = 5

local function file_exists(path)
    local f = io.open(path, "r")
    if f then
        f:close()
        return true
    end
    return false
end

local function write_file_if_missing(path, content)
    if not file_exists(path) then
        local out = io.open(path, "w")
        if out then
            out:write(content)
            out:close()
        end
    end
end

local function ensure_mod_files()
    write_file_if_missing(
        config_file,
        '{\n    "max_message_length": 200,\n    "scan_interval_minutes": 1\n}\n'
    )
    write_file_if_missing(feed_file, "[]\n")
    write_file_if_missing(queue_file, "[]\n")
end

local function get_python_executable()
    if file_exists(venv_python_win) then
        return '"' .. venv_python_win .. '"'
    end
    if file_exists(venv_python_unix) then
        return '"' .. venv_python_unix .. '"'
    end
    return "python3"
end

local function start_background_scanner()
    local ie = minetest.request_insecure_environment()
    if not ie or not ie.os or not ie.os.execute then
        minetest.log(
            "warning",
            "[RSS-Feed in Luanti] Insecure environment not granted. Add 'rss_feed_in_luanti' to secure.trusted_mods."
        )
        return
    end

    local python_bin = get_python_executable()
    local cmd
    if package.config:sub(1, 1) == "\\" then
        cmd = string.format(
            'start "" /B %s -u "%s" --mod-dir "%s" --world "%s" > "%s" 2>&1',
            python_bin,
            main_script,
            modpath,
            worldpath,
            scanner_log
        )
    else
        cmd = string.format(
            '%s -u "%s" --mod-dir "%s" --world "%s" > "%s" 2>&1 &',
            python_bin,
            main_script,
            modpath,
            worldpath,
            scanner_log
        )
    end

    ie.os.execute(cmd)
    minetest.log("action", "[RSS-Feed in Luanti] Started scanner from mod folder for world: " .. worldpath)
end

local function process_rss_queue()
    local file = io.open(queue_file, "r")
    if not file then
        return
    end

    local content = file:read("*a")
    file:close()

    if not content or content == "" or content == "[]" then
        return
    end

    local messages = minetest.parse_json(content)
    if type(messages) == "table" and #messages > 0 then
        local remaining = {}
        local changed = false

        for _, msg in ipairs(messages) do
            -- Deliver if target_world is empty or matches the active worldpath
            if not msg.target_world or msg.target_world == "" or msg.target_world == worldpath then
                local header = string.format("[%s] (%s)", msg.feed_name or "RSS Feed", msg.url or "")
                local body = msg.content or ""
                minetest.chat_send_all(minetest.colorize("#00FFFF", header) .. "\n" .. body)
                changed = true
            else
                table.insert(remaining, msg)
            end
        end

        if changed then
            local out_file = io.open(queue_file, "w")
            if out_file then
                out_file:write(minetest.write_json(remaining) .. "\n")
                out_file:close()
            end
        end
    end
end

ensure_mod_files()
start_background_scanner()

minetest.register_globalstep(function(dtime)
    check_timer = check_timer + dtime
    if check_timer >= CHECK_INTERVAL then
        check_timer = 0
        process_rss_queue()
    end
end)

minetest.log("action", "[RSS-Feed in Luanti] Initialized in mod folder: " .. modpath)
