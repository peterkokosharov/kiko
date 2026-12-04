# SPDX-License-Identifier: MIT
# OpenWrt package skeleton for kiko-wrt (NOT TESTED).
# Place in an OpenWrt feed as package/kiko-wrt/Makefile and adjust PKG_SOURCE_*.

include $(TOPDIR)/rules.mk

PKG_NAME:=kiko-wrt
PKG_VERSION:=0.0.1
PKG_RELEASE:=1

PKG_LICENSE:=MIT
PKG_MAINTAINER:=Peter Kokosharov <peter.kokosharov@gmail.com>

# TODO(Phase0/S8): set real source tarball/commit.
# PKG_SOURCE_PROTO:=git
# PKG_SOURCE_URL:=https://github.com/peterkokosharov/kiko.git
# PKG_SOURCE_VERSION:=<commit>
# PKG_MIRROR_HASH:=skip

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

define Package/kiko-wrt
  SECTION:=net
  CATEGORY:=Network
  TITLE:=kiko-wrt (small proxy, libkiko)
  DEPENDS:=+libubox +libuclient +libustream-openssl +libjson-c +libuci
endef

define Package/kiko-wrt/description
  Small OpenWrt-first proxy built on libkiko (skeleton).
endef

CMAKE_SOURCE_SUBDIR:=embedded/libkiko

define Package/kiko-wrt/install
	$(INSTALL_DIR) $(1)/usr/sbin
	# $(INSTALL_BIN) $(PKG_BUILD_DIR)/kiko-wrt $(1)/usr/sbin/kiko-wrt
	$(INSTALL_DIR) $(1)/etc/init.d
	$(INSTALL_BIN) ./files/kiko-wrt.init $(1)/etc/init.d/kiko-wrt
	$(INSTALL_DIR) $(1)/etc/config
	$(INSTALL_CONF) ./files/kiko-wrt.config $(1)/etc/config/kiko-wrt
endef

$(eval $(call BuildPackage,kiko-wrt))
