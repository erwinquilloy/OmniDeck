--[[
  OmniDeck (Ethos) PARAMS page: the PX4 lists. params.lua loads this file only when a PX4 shows up
  (mLRS with Tx Ser Port = cbridge, HEARTBEAT autopilot 12), so radios that never see one don't
  carry it: X18 and the smaller Ethos radios are short of Lua memory. The same code as EdgeTX's
  params.lua PX4 part; its state lives in params.lua's P.PX (TYPE, L, job).

  Built in, as ArduPilot's: px4clist.lua / px4plist.lua (tools/gen_px4_builtin.py makes them from
  tools/px4lists/px4_*_default.txt, PX4's parameter reference). With Params page = User the pilot's
  own lists/px4_copter.txt / lists/px4_plane.txt replaces that list (an update never touches those):
    [GROUP] / [GROUP] flight, then  NAME | label | step | min | max | unit | options
  options: value:name pairs ("1:Hold,2:Return,5:Terminate"); PX4's values have gaps.
  A VTOL gets the plane list, then the copter rows it doesn't have yet, their tabs as "MC ...".
]]
local M = {}
local P, trim, MAX_EXTRA, MAX_GROUPS = nil, nil, 100, 14
local floor = math.floor

-- params.lua hands over its module and the helpers the parser shares with params.txt
function M.init(p, trimFn, maxRows, maxGroups)
  P, trim, MAX_EXTRA, MAX_GROUPS = p, trimFn, maxRows or 100, maxGroups or 14
end

-- the file's lines (a list); nil when it isn't there (Ethos gives a line per read)
local function readLines(path)
  local f = io.open(path, "r")
  if not f then return nil end
  local parts = {}
  for _ = 1, 400 do
    local ok, l = pcall(f.read, f, "*l")
    if not ok or l == nil then break end
    parts[#parts + 1] = l
  end
  pcall(f.close, f)
  local lines = {}
  for l in string.gmatch(table.concat(parts, "\n") .. "\n", "([^\n]*)\n") do lines[#lines + 1] = l end
  return lines
end

-- one line of a list file into job J (J.cur / J.fl: the tab the rows go to; J.n: line number)
local function parseLine(J, line)
  local X = P.px4x
  J.n = J.n + 1
  local n = J.n
  line = trim(string.gsub(string.gsub(line, "\r", ""), "#.*$", ""))
  if line == "" then return end
  local g, rest = string.match(line, "^%[([^%]]+)%](.*)$")
  if g then
    g, rest = string.upper(trim(g)), string.lower(trim(rest))
    if g == "" or (rest ~= "" and rest ~= "flight") then
      X.skipped, X.badLine = X.skipped + 1, X.badLine or n
    else
      J.cur, J.fl = string.sub((J.prefix or "") .. g, 1, 12), rest == "flight"
    end
    return
  end
  local f = {}
  for part in string.gmatch(line .. "|", "([^|]*)|") do f[#f + 1] = trim(part) end
  local name = string.upper(f[1] or "")
  local step, mn, mx = tonumber(f[3] or ""), tonumber(f[4] or ""), tonumber(f[5] or "")
  local ov, om, okOpt = nil, nil, true
  if f[7] and f[7] ~= "" then
    ov, om = {}, {}
    for pair in string.gmatch(f[7], "[^,]+") do
      local v, nm = string.match(pair, "^%s*(-?%d+)%s*:%s*(.-)%s*$")
      v = tonumber(v)
      if not v or nm == "" or om[v] then okOpt = false break end
      ov[#ov + 1], om[v] = v, nm
    end
    table.sort(ov)
    if #ov == 0 then okOpt = false end
  end
  local bad = not string.match(name, "^[A-Z][A-Z0-9_]*$") or #name > 16 or not okOpt
    or (f[3] and f[3] ~= "" and not (step and step > 0))
    or (f[4] and f[4] ~= "" and not mn) or (f[5] and f[5] ~= "" and not mx) or (mn and mx and mn > mx)
  if bad or X.rows >= MAX_EXTRA then
    X.skipped, X.badLine = X.skipped + 1, X.badLine or n
    return
  end
  if J.known[name] then X.skipped = X.skipped + 1 return end   -- listed already (a VTOL's copter rows the plane has)
  local tabs, g2 = J.tabs, J.cur
  if not tabs[g2] then
    if tabs.n >= MAX_GROUPS then g2 = "OTHER" end
    if not tabs[g2] then tabs[g2] = true tabs.n = tabs.n + 1 end
  end
  local dec = nil
  if ov then step, mn, mx, dec = 1, ov[1], ov[#ov], 0
  elseif step then
    dec = 0
    while dec < 6 and math.abs(step * 10 ^ dec - floor(step * 10 ^ dec + 0.5)) > 1e-6 do dec = dec + 1 end
  end
  J.list[#J.list + 1] = { g2, name, (f[2] and f[2] ~= "") and f[2] or name, f[6] or "", mn, mx, step, dec,
                          ov and "px4" or nil, nil, px4 = true, ov = ov, om = om, fl = J.fl or nil,
                          free = (not ov and (mn == nil or mx == nil)) or nil }
  J.known[name] = true
  X.rows = X.rows + 1
end

-- Params page = User: the pilot's lists/px4_<kind>.txt (nil when there is none, or Auto: built in)
local function fileLines(kind)
  if P.UL.mode ~= 2 then return nil, nil end
  return readLines((P.UL.dir or "") .. "lists/px4_" .. kind .. ".txt"), "lists/px4_" .. kind .. ".txt"
end
local BUILTIN = { copter = "px4clist.lua", plane = "px4plist.lua" }
-- the built-in rows of kind into job J: a VTOL's copter rows the plane list has already are left
-- out, the others get their tab as "MC ..."
local function addBuiltin(J, kind)
  local X, fname = P.px4x, BUILTIN[kind]
  local ok, rows = pcall(P.AV.load, "px4" .. kind)
  if not ok or type(rows) ~= "table" then return fname .. ": " .. tostring(ok and "not a list" or rows) end
  local tabs = J.tabs
  for _, r in ipairs(rows) do
    if J.known[r[2]] then X.skipped = X.skipped + 1
    else
      local g = J.prefix and string.sub(J.prefix .. r[1], 1, 12) or r[1]
      if not tabs[g] then
        if tabs.n >= MAX_GROUPS then g = "OTHER" end
        if not tabs[g] then tabs[g] = true tabs.n = tabs.n + 1 end
      end
      r[1] = g
      J.list[#J.list + 1], J.known[r[2]] = r, true
      X.rows = X.rows + 1
    end
  end
  J.files[#J.files + 1] = fname
end

-- params.txt's @px4_<part> rows onto a built-in part of job J (the tabs J keeps count of, too)
local function px4Extra(J, pt, parse)
  local keep = P.extra
  P.extra = J.x or { file = true, added = 0, skipped = 0, badLine = nil }
  parse(P.extraText, J.list, "px4_" .. pt[1], pt[2])
  J.x, P.extra = P.extra, keep
  for _, r in ipairs(J.list) do
    if not J.tabs[r[1]] then J.tabs[r[1]] = true J.tabs.n = J.tabs.n + 1 end
    J.known[r[2]] = true
  end
end
-- the list for kind: a built-in part in one call, a pilot's text file LINES lines per call (Ethos has
-- no per-update instruction limit; a few calls keep a long file from stalling one paint). nil while
-- loading or when it failed (P.px4x.err says)
local LINES = 25
function M.step(kind)
  local PX = P.PX
  if PX.L[kind] then return PX.L[kind] end
  local J = PX.job
  if not J or J.kind ~= kind then
    if P.px4x.err and P.px4x.kind == kind then return nil end   -- failed already: not every update
    P.px4x = { file = nil, rows = 0, skipped = 0, badLine = nil, err = nil, kind = kind }
    J = { kind = kind, parts = kind == "vtol" and { { "plane" }, { "copter", "MC " } } or { { kind } },
          pi = 1, lines = nil, li = 1, list = {}, known = {}, tabs = { n = 0 }, files = {} }
    PX.job = J
  end
  local budget = LINES
  while budget > 0 do
    if J.xpart then px4Extra(J, J.xpart, P.parseExtra) J.xpart = nil return nil end
    if not J.lines then
      local pt = J.parts[J.pi]
      local lines, fname = fileLines(pt[1])
      J.li, J.n, J.prefix, J.cur, J.fl = 1, 0, pt[2], "OTHER", false
      if lines then
        J.lines = lines
        J.files[#J.files + 1] = fname
        return nil                     -- reading the file was this update's work
      end
      local err = addBuiltin(J, pt[1])
      if err then P.px4x.err, PX.job = err, nil return nil end
      J.lines = {}                     -- done: the next call goes on to the next part
      if P.extraText then J.xpart = pt end   -- ...after params.txt's rows for it
      return nil
    end
    if J.li > #J.lines then
      J.pi, J.lines = J.pi + 1, nil
      if J.pi > #J.parts then
        PX.job = nil
        P.px4x.file = table.concat(J.files, " + ")
        if #J.list == 0 then P.px4x.err = P.px4x.file .. ": no rows" return nil end
        J.list.x = J.x
        PX.L[kind] = J.list
        return J.list
      end
    else
      parseLine(J, J.lines[J.li])
      J.li = J.li + 1
      budget = budget - 1
    end
  end
  return nil
end

return M
