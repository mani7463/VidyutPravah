import React, { useState } from "react";
import { Modal } from "../ui/Modal";

export function AddCustomerModal({ isOpen, nextCustomerSeq, existingCustomers, onClose, onCreate }) {
  const [meterNo, setMeterNo] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [mobile, setMobile] = useState("");
  const [address, setAddress] = useState("");
  const [password, setPassword] = useState("customer123");
  const [error, setError] = useState("");

  const handleSubmit = () => {
    const customMeter = meterNo.trim().toUpperCase();
    const trimName = name.trim();
    const trimEmail = email.trim();
    const trimMobile = mobile.trim();
    const trimAddress = address.trim();

    if (!trimName || !trimEmail || !trimMobile || !trimAddress || !password) {
      setError("Please fill in all required customer fields.");
      return;
    }
    if (existingCustomers.some((c) => c.email.toLowerCase() === trimEmail.toLowerCase())) {
      setError("A customer with this email already exists.");
      return;
    }
    if (customMeter && existingCustomers.some((c) => c.id.toUpperCase() === customMeter)) {
      setError("A customer with this Meter Service Number already exists.");
      return;
    }

    onCreate({
      customMeter,
      name: trimName,
      email: trimEmail,
      mobile: trimMobile,
      address: trimAddress,
      demoPassword: password,
    });
    setMeterNo("");
    setName("");
    setEmail("");
    setMobile("");
    setAddress("");
    setPassword("customer123");
    setError("");
    onClose();
  };

  return (
    <Modal
      isOpen={isOpen}
      title="Add New Customer"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="btn btn-primary" onClick={handleSubmit}>
            Create Customer
          </button>
        </>
      }
    >
      {error && <div className="banner error visible">{error}</div>}
      <form onSubmit={(e) => e.preventDefault()} noValidate>
        <div className="form-group">
          <label htmlFor="newCustMeter">
            Meter Service Number{" "}
            <span style={{ color: "var(--slate-400)", fontWeight: 500 }}>
              (optional — auto-generated if blank)
            </span>
          </label>
          <input
            type="text"
            id="newCustMeter"
            className="control"
            placeholder={`e.g. MSN-${nextCustomerSeq}`}
            value={meterNo}
            onChange={(e) => setMeterNo(e.target.value)}
          />
        </div>
        <div className="form-group">
          <label htmlFor="newCustName">
            Full Name <span className="req">*</span>
          </label>
          <input
            type="text"
            id="newCustName"
            className="control"
            placeholder="e.g. Meera Iyer"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <div className="form-group">
          <label htmlFor="newCustEmail">
            Email ID <span className="req">*</span>
          </label>
          <input
            type="email"
            id="newCustEmail"
            className="control"
            placeholder="meera.iyer@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <div className="form-group">
          <label htmlFor="newCustMobile">
            Mobile Number <span className="req">*</span>
          </label>
          <input
            type="text"
            id="newCustMobile"
            className="control"
            placeholder="+91 98765 00000"
            value={mobile}
            onChange={(e) => setMobile(e.target.value)}
          />
        </div>
        <div className="form-group">
          <label htmlFor="newCustAddress">
            Address <span className="req">*</span>
          </label>
          <textarea
            id="newCustAddress"
            className="control"
            placeholder="Full residential or commercial address"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
        </div>
        <div className="form-group">
          <label htmlFor="newCustPass">
            Demo Password <span className="req">*</span>
          </label>
          <input
            type="text"
            id="newCustPass"
            className="control"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>
      </form>
    </Modal>
  );
}
