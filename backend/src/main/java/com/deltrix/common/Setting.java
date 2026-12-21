package com.deltrix.common;

import jakarta.persistence.*;

/** Runtime configuration key-value pair stored in database (table: settings). */
@Entity
@Table(name = "settings")
public class Setting {

    @Id
    @Column(name = "setting_key", nullable = false, length = 60)
    private String settingKey;

    @Column(name = "setting_value", nullable = false, length = 200)
    private String settingValue;

    public String getSettingKey() {
        return settingKey;
    }

    public void setSettingKey(String settingKey) {
        this.settingKey = settingKey;
    }

    public String getSettingValue() {
        return settingValue;
    }

    public void setSettingValue(String settingValue) {
        this.settingValue = settingValue;
    }
}
