import React, { useState } from "react";
import { Modal } from "../ui/Modal";

export function AddEmployeeModal({ isOpen, existingEmployees, onClose, onCreate }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [department, setDepartment] = useState("");
  const [mobile, setMobile] = useState("");
  const [password, setPassword] = useState("employee123");
  const [error, setError] = useState("");

  const handleSubmit = () => {
    const trimName = name.trim();
    const trimEmail = email.trim();
    const trimDept = department.trim();
    const trimMobile = mobile.trim();

    if (!trimName || !trimEmail || !trimDept || !trimMobile || !password) {
      setError("Please fill in all required employee fields.");
      return;
    }
    if (existingEmployees.some((e) => e.email.toLowerCase() === trimEmail.toLowerCase())) {
      setError("An employee with this email already exists.");
      return;
    }

    onCreate({
      name: trimName,
      email: trimEmail,
      department: trimDept,
      mobile: trimMobile,
      demoPassword: password,
    });
    setName("");
    setEmail("");
    setDepartment("");
    setMobile("");
    setPassword("employee123");
    setError("");
    onClose();
  };

  return (
    <Modal
      isOpen={isOpen}
      title="Add New Employee"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="btn btn-primary" onClick={handleSubmit}>
            Create Employee
          </button>
        </>
      }
    >
      {error && <div className="banner error visible">{error}</div>}
      <form onSubmit={(e) => e.preventDefault()} noValidate>
        <div className="form-group">
          <label htmlFor="newEmpName">
            Full Name <span className="req">*</span>
          </label>
          <input
            type="text"
            id="newEmpName"
            className="control"
            placeholder="e.g. Suresh Kulkarni"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <div className="form-group">
          <label htmlFor="newEmpEmail">
            Email ID <span className="req">*</span>
          </label>
          <input
            type="email"
            id="newEmpEmail"
            className="control"
            placeholder="suresh.k@gridsaathi.in"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="form-group">
          <label htmlFor="newEmpDept">
            Zone / Department <span className="req">*</span>
          </label>
          <input
            type="text"
            id="newEmpDept"
            className="control"
            placeholder="e.g. Field Ops – South Zone"
            value={department}
            onChange={(e) => setDepartment(e.target.value)}
          />
        </div>
        <div className="form-group">
          <label htmlFor="newEmpMobile">
            Mobile Number <span className="req">*</span>
          </label>
          <input
            type="text"
            id="newEmpMobile"
            className="control"
            placeholder="+91 99003 11223"
            value={mobile}
            onChange={(e) => setMobile(e.target.value)}
          />
        </div>
        <div className="form-group">
          <label htmlFor="newEmpPass">
            Demo Password <span className="req">*</span>
          </label>
          <input
            type="text"
            id="newEmpPass"
            className="control"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
      </form>
    </Modal>
  );
}
