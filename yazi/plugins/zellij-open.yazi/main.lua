local hovered = ya.sync(function()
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
    local path = hovered()
    if not path then return end
    -- Pass arguments directly, without a shell interpreting file names.
    local action = job.args[1] == "diff" and "--diff" or "--open"
    local output, err = Command(os.getenv("ZELLIJ_HELIX_PYTHON"))
      :arg({ os.getenv("ZELLIJ_HELIX_SCRIPT"), action, path }):output()
    if not output or not output.status.success then
      ya.notify({ title = "Helix", content = output and output.stderr or tostring(err),
        level = "error", timeout = 8 })
    end
  end,
}
