-- RSS-Feed in Luanti: Reads world feed subscriptions and plain-text feed files from modpath/Feeds
local modpath = minetest.get_modpath(minetest.get_current_modname())
local worldpath = minetest.get_worldpath()

local feeds_dir = modpath .. "/Feeds"
local sub_file = worldpath .. "/rss_subscribed_feeds.json"
local state_file = worldpath .. "/rss_chat_state.json"

local WELCOME_MESSAGE = "Thanks that you test the Mod RSS in Luanti!Please give a review on ContentDB and execute the install skript,if you do not alredy have!\n-The Dev"

local check_timer = 0
local CHECK_INTERVAL = 5
local welcome_sent = false

local function read_json_file(path, fallback)
    local f = io.open(path, "r")
    if not f then
        return fallback
    end
    local raw = f:read("*a")
    f:close()
    if not raw or raw == "" then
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

-- Simple deterministic 16-hex-char fallback key if needed
local function fallback_key(str)
    local h1 = 2166136261
    for i = 1, #str do
        h1 = (h1 * 16777619 + string.byte(str, i)) % 4294967296
    end
    return string.format("%016x", h1)
end

-- Compute SHA-1 hex digest in pure Lua to match Python's hashlib.sha1(source.encode()).hexdigest()[:16]
local function sha1_hex16(msg)
    local function rol(x, n)
        x = x % 4294967296
        return ((x * (2 ^ n)) % 4294967296) + math.floor(x / (2 ^ (32 - n)))
    end

    local bytes = {string.byte(msg, 1, #msg)}
    local bit_len = #bytes * 8
    bytes[#bytes + 1] = 0x80
    while (#bytes % 64) ~= 56 do
        bytes[#bytes + 1] = 0x00
    end

    local high = math.floor(bit_len / 4294967296)
    local low = bit_len % 4294967296
    for i = 3, 0, -1 do
        bytes[#bytes + 1] = math.floor(high / (2 ^ (i * 8))) % 256
    end
    for i = 3, 0, -1 do
        bytes[#bytes + 1] = math.floor(low / (2 ^ (i * 8))) % 256
    end

    local h0, h1, h2, h3, h4 = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0

    for chunk = 1, #bytes, 64 do
        local w = {}
        for i = 0, 15 do
            local idx = chunk + i * 4
            w[i] = bytes[idx] * 16777216 + bytes[idx + 1] * 65536 + bytes[idx + 2] * 256 + bytes[idx + 3]
        end
        for i = 16, 79 do
            local val = w[i - 3]
            for _, k in ipairs({i - 8, i - 14, i - 16}) do
                local a, b = val, w[k]
                local xor_res = 0
                for bit = 0, 31 do
                    local p = 2 ^ bit
                    local ba = math.floor(a / p) % 2
                    local bb = math.floor(b / p) % 2
                    if ba ~= bb then
                        xor_res = xor_res + p
                    end
                end
                val = xor_res
            end
            w[i] = rol(val, 1)
        end

        local a, b, c, d, e = h0, h1, h2, h3, h4
        for i = 0, 79 do
            local f, k
            if i < 20 then
                f = d + (b % 4294967296)
                k = 0x5A827999
            elseif i < 40 then
                f = b
                k = 0x6ED9EBA1
            elseif i < 60 then
                f = b
                k = 0x8F1BBCDC
            else
                f = b
                k = 0xCA62C1D6
            end
            local temp = (rol(a, 5) + f + e + k + w[i]) % 4294967296
            e = d
            d = c
            c = rol(b, 30)
            b = a
            a = temp
        end

        h0 = (h0 + a) % 4294967296
        h1 = (h1 + b) % 4294967296
        h2 = (h2 + c) % 4294967296
        h3 = (h3 + d) % 4294967296
        h4 = (h4 + e) % 4294967296
    end

    local digest = string.format("%08x%08x%08x%08x%08x", h0, h1, h2, h3, h4)
    return digest:sub(1, 16)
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

    local state = read_json_file(state_file, {})
    local state_changed = false

    for _, feed_url in ipairs(subscribed) do
        if type(feed_url) == "string" and feed_url ~= "" then
            local ok_key, key = pcall(sha1_hex16, feed_url)
            if not ok_key or not key or #key ~= 16 then
                key = fallback_key(feed_url)
            end

            local txt_path = feeds_dir .. "/" .. key .. ".txt"
            local tf = io.open(txt_path, "r")
            if tf then
                local content = tf:read("*a") or ""
                tf:close()

                local lines = {}
                for line in content:gmatch("[^\r\n]+") do
                    table.insert(lines, line)
                end

                local last_sent = tonumber(state[key]) or 0
                if #lines > last_sent then
                    for i = last_sent + 1, #lines do
                        minetest.chat_send_all(minetest.colorize("#00FFFF", lines[i]))
                    end
                    state[key] = #lines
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
