set -eu
mkdir -p /repo /fixture/DEBIAN /fixture/usr/share/multimin
for pkg in mm-alpha mm-beta mm-gamma; do
  for version in 1 2; do
    cat > /fixture/DEBIAN/control <<END
Package: $pkg
Version: $version
Architecture: all
Maintainer: Multimin Lab <test@example.invalid>
Description: Disposable update test
END
    echo "$version" > /fixture/usr/share/multimin/"$pkg"
    dpkg-deb --build /fixture "/repo/${pkg}_${version}.deb"
  done
  rm /fixture/usr/share/multimin/"$pkg"
done
dpkg -i /repo/*_1.deb
cd /repo
dpkg-scanpackages . /dev/null > Packages
rm -f /etc/apt/sources.list.d/debian.sources
echo 'deb [trusted=yes] file:/repo ./' >/etc/apt/sources.list
apt-get update
