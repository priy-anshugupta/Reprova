"""Local candidate variants generated separately from test construction."""

from reprova.demo import diff


def candidates(s, src):
    def replace(old, *new):
        if src.count(old) != 1 or len(new) != 3:
            raise ValueError(f"Unexpected source in {s.key}")
        return {
            name: diff(s.path, src, src.replace(old, body))
            for name, body in zip(("reference", "partial", "regression"), new, strict=True)
        }

    if s.key in ("environment", "attributes"):
        token = (
            "elif isinstance(sub, ast.Subscript)"
            if s.key == "environment"
            else "elif isinstance(node, ast.Attribute)"
        )
        name = "sub" if s.key == "environment" else "node"
        return replace(
            token,
            token + f" and isinstance({name}.ctx, ast.Load)",
            token + f" and not isinstance({name}.ctx, ast.Store)",
            token + " and False",
        )
    if s.key == "exports":
        token = "for stmt in tree.body:"
        return replace(
            token,
            "for stmt in reversed(tree.body):",
            "for stmt in sorted(reversed(tree.body), key=lambda x: not isinstance(x, ast.Assign)):",
            "for stmt in reversed(tree.body) if len(tree.body)>1 else []:",
        )
    if s.key == "routes":
        return replace(
            'not view_name.startswith("include")',
            'view_name != "include"',
            'not view_name.startswith("included")',
            'view_name.startswith("include")',
        )
    if s.key == "nested":
        token = "for s in block\n        )"
        recursive = "for statement in block for s in ast.walk(statement)\n        )"
        return replace(
            token,
            recursive,
            "for statement in block for s in (ast.walk(statement) if isinstance(stmt, ast.If) else [statement])\n        )",
            recursive
            + "\n        if any(isinstance(child, ast.FunctionDef) and any(isinstance(item, ast.FunctionDef) for item in child.body) for block in blocks for child in block):\n            has_defs = False",
        )
    if s.key == "headers":
        token = "        for block in blocks:\n            out.extend(_module_statements(block))"
        cond = "        if isinstance(stmt, ast.If):\n            out.append(ast.Expr(value=stmt.test))\n"
        both = (
            cond
            + "        elif isinstance(stmt, (ast.With, ast.AsyncWith)):\n            out.extend(ast.Expr(value=item.context_expr) for item in stmt.items)\n"
        )
        return replace(
            token,
            both + token,
            cond + token,
            both + token + "\n        if isinstance(stmt, ast.If):\n            out.append(stmt)",
        )
    if s.key == "fields":
        token = """        elif (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
        ):
            name = stmt.targets[0].id
            if name.startswith("__"):
                continue
            value = stmt.value
            kind = _dotted(value.func) if isinstance(value, ast.Call) else None
            fields.append((name, kind or type(value).__name__.lower()))"""
        fix = """        elif isinstance(stmt, ast.Assign):
            value = stmt.value
            kind = _dotted(value.func) if isinstance(value, ast.Call) else None
            for target in stmt.targets:
                if isinstance(target, ast.Name) and not target.id.startswith("__"):
                    fields.append((target.id, kind or type(value).__name__.lower()))"""
        return replace(
            token,
            fix,
            fix.replace("stmt.targets:", "stmt.targets[:2]:"),
            fix.replace(' and not target.id.startswith("__")', ""),
        )
    raise ValueError(s.key)
