-- RSS-Feed in Luanti: Reads world subscriptions and plain-text feed files from modpath/Feeds
local modpath = minetest.get_modpath(minetest.get_current_modname())
local worldpath = minetest.get_worldpath()

local feeds_dir = modpath .. "/Feeds"
local sub_file = worldpath .. "/rss_subscribed_feeds.json"
local state_file = worldpath .. "/rss_chat_state.json"

local WELCOME_MESSAGE = "Thanks that you test the Mod RSS in Luanti!Please give a review on ContentDB and execute the install skript,if you do not alredy have!\n-The Dev"

local check_timer = 0
local CHECK_INTERVAL = 5
local welcome_sent = false

local function trim(s)
    return (s:gsub("^%s+", ""):gsub("%s+$", ""))
end

local function make_feed_filename(source)
    -- Match Python's make_feed_filename(source) so both sides use the exact same .txt file
    local cleaned = trim(source):gsub("^[Hh][Tt][Tt][Pp][Ss]?://", "")
    local slug = cleaned:gsub("[^A-Za-z0-9._-]+", "_"):gsub("^_+", ""):gsub("_+$", "")
    if slug == "" then
        slug = "feed"
    end
    if slug:sub(-4) == ".txt" then
        return slug
    end
    return slug .. ".txt"
end

local function read_json_file(path, fallback)
    local f = io.open(path, "r")
    if not f then
        return fallback
    end
    local raw = f:read("*a")
    f:close()
    if not raw or trim(raw) == "" then
        return fallback
    end
    local ok, decoded = pcall(minetest.parse_json, raw)
    if ok and type(decoded) == "table" then
        return decoded
    end
    return fallback
end

local function write_json_file(path, data)
    local f = io.open(path, "w")
    if not f then
        return
    end
    f:write(minetest.write_json(data) .. "\n")
    f:close()
end

local function ensure_world_subscription_file()
    local f = io.open(sub_file, "r")
    if f then
        f:close()
    else
        write_json_file(sub_file, {})
    end
end

local function post_new_feed_lines()
    local subscribed = read_json_file(sub_file, {})
    if type(subscribed) ~= "table" or #subscribed == 0 then
        return
    end

    -- Track how many lines per feed filename have already been displayed in chat
    local state = read_json_file(state_file, {})
    local state_changed = false

    for _, feed_url in ipairs(subscribed) do
        if type(feed_url) == "string" and trim(feed_url) ~= "" then
            local filename = make_feed_filename(feed_url)
            local txt_path = feeds_dir .. "/" .. filename
            local tf = io.open(txt_path, "r")
            if tf then
                local content = tf:read("*a") or ""
                tf:close()

                local lines = {}
                for line in content:gmatch("[^\r\n]+") do
                    if trim(line) ~= "" then
                        table.insert(lines, line)
                    end
                end

                local last_sent = tonumber(state[filename]) or 0
                if last_sent > #lines then
                    -- Handle file truncation or recreation cleanly
                    last_sent = 0
                end

                if #lines > last_sent then
                    for i = last_sent + 1, #lines do
                        minetest.chat_send_all(minetest.colorize("#00FFFF", lines[i]))
                    end
                    state[filename] = #lines
                    state_changed = true
                end
            end
        end
    end

    if state_changed then
        write_json_file(state_file, state)
    end
end

ensure_world_subscription_file()

minetest.register_on_joinplayer(function()
    if not welcome_sent then
        welcome_sent = true
        minetest.chat_send_all(minetest.colorize("#FFD700", WELCOME_MESSAGE))
    end
end)

minetest.register_globalstep(function(dtime)
    check_timer = check_timer + dtime
    if check_timer >= CHECK_INTERVAL then
        check_timer = 0
        post_new_feed_lines()
    end
end)
