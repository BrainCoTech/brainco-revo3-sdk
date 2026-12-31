"""Read touch operation support from SDK-provided module metadata."""


def supports_value_mode(module) -> bool:
    return module.value_mode_available


def supports_read_mode(modules) -> bool:
    return any(module.read_mode_available for module in modules)
