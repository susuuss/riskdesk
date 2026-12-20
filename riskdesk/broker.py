"""ToolBroker — the only component that touches data sources.

The language model never receives connection details or credentials; it only
sees tool names and JSON schemas. Every execution is permission-checked
against the calling bot's tool allowlist and written to the audit log under
the identity of the human user whose request triggered it.
"""
import json


class ToolError(Exception):
    pass


class ToolBroker:
    def __init__(self, store):
        self.store = store
        self._registry = {}

    def register(self, name, description, parameters, fn, read_only=True):
        self._registry[name] = {
            "name": name,
            "description": description,
            "parameters": parameters,
            "fn": fn,
            "read_only": read_only,
        }

    def catalog(self):
        return [
            {"name": e["name"], "description": e["description"],
             "parameters": e["parameters"], "read_only": e["read_only"]}
            for e in self._registry.values()
        ]

    def specs_for(self, bot):
        allowed = set(bot.get("tools", []))
        return [s for s in self.catalog() if s["name"] in allowed]

    def execute(self, workspace_id, user, bot, name, args):
        args = args or {}
        ok = False
        detail = ""
        try:
            entry = self._registry.get(name)
            if entry is None:
                raise ToolError("unknown tool: %s" % name)
            if name not in set(bot.get("tools", [])):
                raise ToolError("bot '%s' is not permitted to call %s"
                                % (bot.get("name", "?"), name))
            try:
                result = entry["fn"](**args)
            except ToolError:
                raise
            except Exception as exc:
                raise ToolError("%s failed: %s" % (name, exc))
            ok = True
            return result
        except ToolError as exc:
            detail = str(exc)
            raise
        finally:
            self.store.add_audit(workspace_id, user, bot.get("name", "?"),
                                 name, json.dumps(args), ok, detail)
