local target = ya.sync(function(_, action)
  if action == "lazygit" then
    return tostring(cx.active.current.cwd.path)
  end
  local file = cx.active.current.hovered
  if not file then return end
  if file.cha.is_dir then
    ya.emit("enter", {})
    return
  end
  -- Search results (including vcs-files) have a virtual URL but a real path.
  return tostring(file.url.path)
end)

return {
  entry = function(_, job)
    local mode = job.args[1]
    local path = target(mode)
    if not path then return end
    if mode ~= "diff" and mode ~= "lazygit" and not fs.cha(Url(path), true) then
      ya.notify({ title = "zellij-helix", content = "File no longer exists. Use g x to view its deletion diff.",
        level = "warn", timeout = 8 })
      return
    end
    -- Pass arguments directly, without a shell interpreting file names.
    local action = ({ diff = "--diff", lazygit = "--lazygit" })[mode] or "--open"
    local output, err = Command(os.getenv("ZELLIJ_HELIX_PYTHON"))
      :arg({ os.getenv("ZELLIJ_HELIX_SCRIPT"), action, path }):output()
    if not output or not output.status.success then
      ya.notify({ title = "zellij-helix", content = output and output.stderr or tostring(err),
        level = "error", timeout = 8 })
    end
  end,
}
