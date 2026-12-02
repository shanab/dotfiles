# shellcheck shell=bash disable=SC2034  # sourced; the scripts that source it use these
# Shared by arm, disarm and enrol, which run as root on boxdesk.
# Homelab docs/boxdesk-unlock-spec.md, section 3.1.
#
# BOXDESK_UNLOCK_TEST_ROOT moves every path under a test directory, and is honoured only
# when not running as root, as Omarchy's own scripts do: tests never touch the real disk.

TEST_ROOT=""
if ((EUID != 0)) && [[ -n ${BOXDESK_UNLOCK_TEST_ROOT:-} ]]; then
  TEST_ROOT=${BOXDESK_UNLOCK_TEST_ROOT%/}
fi

# The enrolment key: 64 base64 characters, no newline, so Omarchy can read it from stdin.
ENROL_KEY="$TEST_ROOT/etc/cryptsetup-keys.d/boxdesk-enrol.key"
# When and which slot it was enrolled in, readable by all for `boxdesk status`.
ENROLLED="$TEST_ROOT/etc/boxdesk-unlock/enrolled"
DISARM_TIMER=boxdesk-unlock-disarm.timer
PASSWORDLESS=omarchy-setup-security-passwordless-login

die() {
  echo "boxdesk-unlock: $*" >&2
  exit 1
}

need_root() {
  [[ -n $TEST_ROOT ]] || ((EUID == 0)) || die "run as root"
}

# Omarchy's command, where Omarchy's own units look for it. Fails on Omarchy before 4.6.
omarchy_command() {
  local dir
  for dir in ${OMARCHY_PATH:+"$OMARCHY_PATH/bin"} /usr/share/omarchy/bin /usr/bin; do
    if [[ -x $dir/$1 ]]; then
      echo "$dir/$1"
      return 0
    fi
  done
  [[ -z $TEST_ROOT ]] && return 1
  command -v "$1"
}

omarchy_version() {
  omarchy-version 2>/dev/null || cat /usr/share/omarchy/version 2>/dev/null || echo unknown
}

# The LUKS partition under /, as Omarchy finds it.
root_luks_device() {
  local source device
  source=$(findmnt -no SOURCE /) && [[ -n $source ]] || return 1
  device=$(lsblk -nsrpo NAME,TYPE,FSTYPE "${source%%[*}" | awk '$3 == "crypto_LUKS" { print $1; exit }')
  [[ -n $device ]] || return 1
  echo "$device"
}

# The key slot that key file $2 opens on device $1. Returns 2 when it opens none.
keyfile_slot() {
  local out status=0
  out=$(LC_ALL=C cryptsetup open --test-passphrase --verbose --token-type passphrase-only \
    --key-file "$2" "$1" 2>&1) || status=$?
  ((status == 0)) || return 2
  grep -o 'Key slot [0-9]* unlocked' <<<"$out" | grep -o '[0-9]*' | head -1
}

# The enrolment key must be a regular file, root's, mode 0400 (owner not checked in tests).
check_enrol_key() {
  [[ -f $ENROL_KEY && ! -L $ENROL_KEY ]] ||
    die "no enrolment key at $ENROL_KEY: run \`boxdesk unlock-enrol\` at the desk first"
  local owner mode
  read -r owner mode < <(stat -c '%u %a' "$ENROL_KEY")
  [[ $mode == 400 ]] || die "$ENROL_KEY has mode $mode, not 400"
  [[ -n $TEST_ROOT || $owner == 0 ]] || die "$ENROL_KEY isn't owned by root"
}
