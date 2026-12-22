import React from "react";
import { ROLE_META } from "../../constants/config";
import { BrandBoltIcon, LogoutIcon, RoleIcon } from "../Icons";

/**
 * Sticky blue-green header with horizontal, hoverable module navigation tabs.
 */
export function Topbar({
  role,
  userName,
  onLogout,
  navItems = [],
  activeTab,
  onSelectTab,
}) {
  const meta = ROLE_META[role];

  return (
    <header className="topbar">
      <div className="topbar-inner">
        <div className="topbar-brand">
          <div className="brand-mark" aria-hidden="true">
            <BrandBoltIcon size={21} />
          </div>
          <div>
            <div className="topbar-title">
              Vidyut<span>Pravah</span>
            </div>
            <div className="topbar-subtitle">
              Electricity Distribution Management System
            </div>
          </div>
        </div>

        <div className="topbar-actions">
          <span className="role-chip">
            <RoleIcon role={role} size={16} />
            <span>
              {meta?.label}: {userName}
            </span>
          </span>
          <button type="button" className="btn btn-logout" onClick={onLogout}>
            <LogoutIcon size={16} />
            Logout
          </button>
        </div>
      </div>

      {navItems.length > 0 && (
        <nav className="vp-topnav-bar" aria-label={`${meta?.label || "Module"} navigation`}>
          <div className="vp-topnav-inner" role="tablist">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  className={`vp-topnav-btn${isActive ? " active" : ""}`}
                  onClick={() => onSelectTab?.(item.key)}
                >
                  {Icon && <Icon size={16} />}
                  <span>{item.label}</span>
                  {item.badge !== undefined && item.badge !== null && (
                    <span className="vp-topnav-badge">{item.badge}</span>
                  )}
                </button>
              );
            })}
          </div>
        </nav>
      )}
    </header>
  );
}
