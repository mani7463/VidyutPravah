import React, { useEffect, useState } from "react";
import { STATUSES } from "../../constants/config";
import { formatDate, getEmployeeName } from "../../utils/formatters";
import { CategoryBadge, StatusBadge } from "../ui/Badges";
import { Modal } from "../ui/Modal";

export function ComplaintDetailsModal({
  complaint,
  customers,
  employees,
  canUpdateStatus,
  canReassign,
  onClose,
  onSave,
}) {
  const [status, setStatus] = useState(complaint?.status || "Submitted");
  const [assignedEmployeeId, setAssignedEmployeeId] = useState(
    complaint?.assignedEmployeeId || ""
  );

  useEffect(() => {
    if (complaint) {
      setStatus(complaint.status);
      setAssignedEmployeeId(complaint.assignedEmployeeId);
    }
  }, [complaint]);

  if (!complaint) return null;

  const customer = customers.find((c) => c.id === complaint.customerId);
  const empName = getEmployeeName(employees, complaint.assignedEmployeeId);

  const handleSave = () => {
    onSave(complaint.id, {
      newStatus: canUpdateStatus ? status : complaint.status,
      newEmployeeId: canReassign ? assignedEmployeeId : complaint.assignedEmployeeId,
    });
    onClose();
  };

  return (
    <Modal
      isOpen={Boolean(complaint)}
      title={`Complaint Details — ${complaint.id}`}
      onClose={onClose}
      footer={
        canUpdateStatus || canReassign ? (
          <>
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="button" className="btn btn-primary" onClick={handleSave}>
              Save Changes
            </button>
          </>
        ) : undefined
      }
    >
      <div className="detail-grid">
        <div className="detail-box">
          <div className="detail-label">Complaint ID</div>
          <div className="detail-val id-cell">{complaint.id}</div>
        </div>
        <div className="detail-box">
          <div className="detail-label">Current Status</div>
          <div className="detail-val">
            <StatusBadge status={complaint.status} />
          </div>
        </div>
        <div className="detail-box">
          <div className="detail-label">Customer Name</div>
          <div className="detail-val">{complaint.customerName}</div>
        </div>
        <div className="detail-box">
          <div className="detail-label">Meter Service Number</div>
          <div className="detail-val id-cell">{complaint.customerId}</div>
        </div>
        <div className="detail-box">
          <div className="detail-label">Category</div>
          <div className="detail-val">
            <CategoryBadge category={complaint.category} />
          </div>
        </div>
        <div className="detail-box">
          <div className="detail-label">Assigned Employee</div>
          <div className="detail-val">
            {empName} ({complaint.assignedEmployeeId})
          </div>
        </div>
        <div className="detail-box">
          <div className="detail-label">Date Filed</div>
          <div className="detail-val">{formatDate(complaint.dateFiled)}</div>
        </div>
        <div className="detail-box">
          <div className="detail-label">Date Solved</div>
          <div className="detail-val">{formatDate(complaint.dateSolved)}</div>
        </div>
        {customer && (
          <div className="detail-box full">
            <div className="detail-label">Customer Contact</div>
            <div className="detail-val">
              {customer.mobile} • {customer.email}
            </div>
          </div>
        )}
        <div className="detail-box full">
          <div className="detail-label">Location / Address</div>
          <div className="detail-val">{complaint.location}</div>
        </div>
        <div className="detail-box full">
          <div className="detail-label">Complaint Description</div>
          <div className="detail-val" style={{ fontWeight: 500, lineHeight: 1.55 }}>
            {complaint.description}
          </div>
        </div>
      </div>

      {canUpdateStatus && (
        <div className="form-group">
          <label htmlFor="modalStatusSelect">Update Status</label>
          <select
            id="modalStatusSelect"
            className="control"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            {STATUSES.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
        </div>
      )}

      {canReassign && (
        <div className="form-group">
          <label htmlFor="modalAssignSelect">Assign Employee</label>
          <select
            id="modalAssignSelect"
            className="control"
            value={assignedEmployeeId}
            onChange={(e) => setAssignedEmployeeId(e.target.value)}
          >
            {employees.map((emp) => (
              <option key={emp.id} value={emp.id}>
                {emp.name} ({emp.id})
              </option>
            ))}
          </select>
        </div>
      )}
    </Modal>
  );
}
