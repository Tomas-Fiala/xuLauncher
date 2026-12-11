#!/bin/sh
set -eu
umask 022

packaging_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
project_dir=$(dirname -- "$packaging_dir")
output_dir="$project_dir/dist"
build_dir=$(mktemp -d)
trap 'rm -rf -- "$build_dir"' EXIT
trap 'exit 1' HUP INT TERM
package_root="$build_dir/root"

install -d "$package_root/DEBIAN" "$package_root/usr/share/xulauncher/xulauncher"
install -m 0644 "$packaging_dir/control" "$package_root/DEBIAN/control"
install -Dm 0755 "$packaging_dir/xulauncher" "$package_root/usr/bin/xulauncher"
install -Dm 0644 "$packaging_dir/cz.xulauncher.Dock.desktop" \
    "$package_root/usr/share/applications/cz.xulauncher.Dock.desktop"
install -Dm 0644 "$project_dir/README.md" "$package_root/usr/share/doc/xulauncher/README.md"
gzip -n -9 < "$packaging_dir/changelog" > "$package_root/usr/share/doc/xulauncher/changelog.gz"
install -m 0644 "$project_dir/README.cs.md" "$package_root/usr/share/doc/xulauncher/README.cs.md"
install -m 0644 "$project_dir"/xulauncher/*.py "$project_dir/xulauncher/dock.css" \
    "$package_root/usr/share/xulauncher/xulauncher/"
install -d "$package_root/usr/share/xulauncher/xulauncher/locale"
install -m 0644 "$project_dir"/xulauncher/locale/*.json "$package_root/usr/share/xulauncher/xulauncher/locale/"

installed_size=$(du -sk "$package_root/usr" | cut -f1)
printf 'Installed-Size: %s\n' "$installed_size" >> "$package_root/DEBIAN/control"
(
    cd "$package_root"
    find usr -type f -print0 | LC_ALL=C sort -z | xargs -0 md5sum > DEBIAN/md5sums
)

dpkg-deb --root-owner-group --build "$package_root" "$build_dir"
mkdir -p "$output_dir"
for package in "$build_dir"/*.deb; do
    output_file="$output_dir/$(basename -- "$package")"
    mv -f -- "$package" "$output_file"
    printf '%s\n' "$output_file"
done
