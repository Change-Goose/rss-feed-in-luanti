-- RSS-Feed_in_Luanti: World-scoped RSS chat integration
local modpath = minetest.get_modpath(minetest.get_current_modname())
local worldpath = minetest.get_worldpath()

local main_script = modpath .. "/main.py"
local config_file = worldpath .. "/rss_config.json"
local feed_file = worldpath .. "/rss_feed.json"
local queue_file = worldpath .. "/rss_queue.json"

local check_timer = 0
local CHECK_INTERVAL = 5

local function ensure_world_files()
    local cfg = io.open(config_file, "r")
    if cfg then
        cfg:close()
    else
        local out_cfg = io.open(config_file, "w")
        if out_cfg then
            out_cfg:write('{\n    "max_message_length": 200,\n    "scan_interval_minutes": 5\n}\n')
            out_cfg:close()
        end
    end

    local feed = io.open(feed_file, "r")
    if feed then
        feed:close()
    else
        local out_feed = io.open(feed_file, "w")
        if out_feed then
            out_feed:write("[]\n")
            out_feed:close()
        end
    end

    local q = io.open(queue_file, "r")
    if q then
        q:close()
    else
        local out_q = io.open(queue_file, "w")
        if out_q then
            out_q:write("[]\n")
            out_q:close()
        end
    end
end

local function start_background_scanner()
    local ie = minetest.request_insecure_environment()
    if not ie or not ie.os or not ie.os.execute then
        minetest.log(
            "warning",
            "[RSS-Feed_in_Luanti] Mod is not in secure.trusted_mods yet. Launch ui.py once or add 'rss_feed_in_luanti' to secure.trusted_mods."
        )
        return
    end

    local cmd = string.format(
        'python3 "%s" --world "%s" >/dev/null 2>&1 &',
        main_script,
        worldpath
    )
    ie.os.execute(cmd)
    minetest.log("action", "[RSS-Feed_in_Luanti] Started scanner for world: " .. worldpath)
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
        for _, msg in ipairs(messages) do
            local header = string.format("[%s] (%s)", msg.feed_name or "RSS", msg.url or "No URL")
            local body = msg.content or ""
            minetest.chat_send_all(minetest.colorize("#00FFFF", header) .. "\n" .. body)
        end

        local out_file = io.open(queue_file, "w")
        if out_file then
            out_file:write("[]\n")
            out_file:close()
        end
    end
end

ensure_world_files()
start_background_scanner()

minetest.register_globalstep(function(dtime)
    check_timer = check_timer + dtime
    if check_timer >= CHECK_INTERVAL then
        check_timer = 0
        process_rss_queue()
    end
end)

minetest.log("action", "[RSS-Feed_in_Luanti] Mod initialized for world: " .. worldpath)
