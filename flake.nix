{
  description = "Ahmed's machines: Home Manager on boxdesk (stock Omarchy) and boxai (Ubuntu)";

  inputs = {
    # Stable release; bump nixpkgs and Home Manager together.
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
    home-manager = {
      url = "github:nix-community/home-manager/release-26.05";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    { nixpkgs, home-manager, ... }:
    {
      homeConfigurations."shanab@boxdesk" = home-manager.lib.homeManagerConfiguration {
        pkgs = nixpkgs.legacyPackages.x86_64-linux;
        modules = [
          ./nix/common.nix
          ./nix/boxdesk.nix
        ];
      };
      homeConfigurations."shanab@boxai" = home-manager.lib.homeManagerConfiguration {
        pkgs = nixpkgs.legacyPackages.x86_64-linux;
        modules = [
          ./nix/common.nix
          ./nix/boxai.nix
        ];
      };
    };
}
