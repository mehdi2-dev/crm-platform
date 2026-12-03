export const LEAD_STATUS: Record<string, string> = {
  new: "Yeni", contacted: "İletişime geçildi", qualified: "Nitelikli",
  unqualified: "Niteliksiz", converted: "Müşteriye dönüştü",
};
export const LEAD_SOURCE: Record<string, string> = {
  website: "Web sitesi", referral: "Tavsiye", phone: "Telefon", event: "Etkinlik",
  social: "Sosyal medya", other: "Diğer",
};
export const CUSTOMER_TYPE: Record<string, string> = { individual: "Bireysel", corporate: "Kurumsal" };
export const PRODUCT_TYPE: Record<string, string> = { physical: "Fiziksel ürün", service: "Hizmet" };
export const INTERACTION_TYPE: Record<string, string> = {
  call: "Telefon", meeting: "Toplantı", email: "E-posta", visit: "Ziyaret", other: "Diğer",
};
export const MOVEMENT_TYPE: Record<string, string> = {
  sale: "Satış", cancel_return: "İptal iadesi", manual_adjustment: "Manuel düzeltme",
  initial: "Açılış stoğu",
};
export const MATCH_FIELD: Record<string, string> = {
  email: "E-posta", phone: "Telefon", tax_number: "Vergi numarası",
};
export const ENTITY_TYPE: Record<string, string> = { lead: "Lead", customer: "Müşteri", contact: "İletişim kişisi" };

export const STATUS_TONE: Record<string, "neutral" | "info" | "success" | "warning" | "danger"> = {
  new: "info", contacted: "info", qualified: "success", unqualified: "danger", converted: "success",
};
