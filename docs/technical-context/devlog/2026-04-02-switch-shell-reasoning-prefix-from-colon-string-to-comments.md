# 2026-04-02 Switch Shell Reasoning Prefix From Colon String To Comments

## Problem

The shell prompt previously encouraged reasoning prefixes like:

```sh
: 'Checking the file'; sed -n '1,20p' file.py
```

That was brittle because natural-language text is not shell-safe payload.

A single apostrophe in normal English such as `didn't` breaks the quoting and leaves the shell in continuation mode (`>`), after which later inputs are appended instead of executed.

## Resolution

For shell environments, the prompt now tells the model to use brief `# ...` comment lines for notes and to avoid wrapping natural-language notes inside shell strings.

This stays concise and becomes compatible with the current shell-block submit mode, where multi-line assistant replies are submitted atomically.
