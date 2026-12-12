"""Project-wide configuration constants for the PC Build Compatibility Advisor."""

# Base system overhead (fans, motherboard VRMs, SSDs, USB peripherals) in Watts.
BASE_SYSTEM_OVERHEAD_W = 60

# Recommended PSU headroom multiplier (1.25 = 25% safety margin above peak TDP).
PSU_SAFETY_MARGIN = 1.25

# Minimum tier gap between CPU and GPU (scale 1-5) that triggers a bottleneck warning.
BOTTLENECK_TIER_GAP = 2

# Required hardware categories for a complete PC build.
REQUIRED_CATEGORIES = ("CPU", "Motherboard", "RAM", "GPU", "PSU", "Case", "Cooler")
