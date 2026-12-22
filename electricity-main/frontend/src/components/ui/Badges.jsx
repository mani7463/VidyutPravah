import React from "react";
import { getCategoryClass, getStatusSlug } from "../../utils/formatters";

export function StatusBadge({ status }) {
  return (
    <span className={`status-badge status-${getStatusSlug(status)}`}>
      {status}
    </span>
  );
}

export function CategoryBadge({ category }) {
  return (
    <span className={`category-badge ${getCategoryClass(category)}`}>
      {category}
    </span>
  );
}
